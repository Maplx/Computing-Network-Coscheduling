"""EJLD-framework core (07-28 slides): two-sided compositional-property pruning.

Terminology (07-28 slides; supersedes the older jld_pruning_core naming):
  ejld      "edge job-level dependency" -- for one data edge (tau_p -> tau_c), the
            mapping consumer job -> producer job for every consumer job released in
            the hyperperiod (= the older code's "pattern"). Implemented as class EJLD.
  EJLD set  all candidate ejlds of one edge (order-preserving + timing-feasible).
  gjld      "graph JLD" -- one ejld chosen per data edge (= one candidate job DAG).

DA definition (implicit communication: read = job start, write = job finish):
  the job chain of consumer C_j reading P_i has
      DA = f(C_{j+1}) - s(P_i)
  i.e. finish of the NEXT sink job minus start of the source job (the data's
  influence ends when the next output replaces it -- the full Guenzel MDA, NOT the
  reduced one the older jld_pruning_core used).

Schedule-independent per-chain bounds (W = WCET = BCET; implicit deadlines d = r+T;
phase 0):
  ES_i = r(P_i)                                  producer earliest start
  LS_i = min(d(P_i) - W, d(C_first(i)) - 2W)     producer latest start; the EARLIEST
                                                 reader of P_i in this ejld binds it
                                                 (shared-producer consistency)
  DA_UB(j) = d(C_{j+1}) - ES_sigma(j)            producer earliest, next sink latest
  DA_LB(j) = r(C_{j+1}) + W - LS_sigma(j)        producer latest, next sink earliest
Note DA_LB >= 3W automatically: LS_i <= d(C_j) - 2W = r(C_{j+1}) - 2W (so no extra
physical-floor clamp is needed).

Per-ejld aggregates (slide 22):
  DA_max^UB = max_j DA_UB(j)  upper bound on the LARGEST chain DA under any schedule
  DA_max^LB = max_j DA_LB(j)  lower bound on the largest chain DA under any schedule
  DA_min^LB = min_j DA_LB(j)  lower bound on the SMALLEST chain DA under any schedule

Extended compositional property (per-edge overlapping segments; junction task k is
consumer of one edge and producer of the next; identity of slide 24 with the overlap
term f(tau_{k,q+1}) - s(tau_{k,q}) sandwiched in [2*WCET_k, 2*T_k]):
  DA_max(E,S) <= sum_e DA_max(e,S)                      - 2*sum_{junc k} WCET_k
  DA_max(E,S) >= DA_max(e_q,S) + sum_{e!=q} DA_min(e,S) - 2*sum_{junc k} T_k
Plugging in the schedule-independent per-ejld bounds gives the two gjld tests:
  CERTIFIED  (sufficient):  for every chain E:
      sum_e DA_max^UB(p_e) - 2*sum_junc WCET  <  L_E
      ==> any schedulable realization of the gjld meets every chain bound.
  IMPOSSIBLE (necessary violated): for some chain E:
      max_q [ DA_max^LB(p_q) + sum_{e!=q} DA_min^LB(p_e) ] - 2*sum_junc T_k  >=  L_E
      ==> NO schedule of this gjld can meet that chain bound.
  In between: undecided -- needs an actual schedule + DA check (framework steps 6-7).

Because every per-edge quantity is a bound valid for ANY schedule and the cross-edge
overlap is absorbed by the junction constants, no cross-edge timing consistency is
assumed anywhere (the flaw of the old best-case estimate is gone by construction).

Compute-only for now (no network jobs); EJLD carries its DataEdge so the network-job
expansion (slides 10-12) can be added later without changing callers.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from math import floor

EPS = 1e-9
W = 1.0

# ---------------------------------------------------------------------------------
# LOCAL-edge freshness floor (see DataEdge.p_oldest)
# ---------------------------------------------------------------------------------
# On a same-ECU edge the producer's output lives in a shared register and is
# destroyed the moment the NEXT producer job writes, so a consumer cannot read an
# arbitrarily old producer job -- the old one is simply gone. The one-sided timing
# filter (p_latest) does not express this, so the EJLD set used to contain ejlds no
# schedule can realize (e.g. "every consumer reads P_0").
#
# NOT applicable to REMOTE edges: there the consumer reads a local copy refreshed on
# FRAME ARRIVAL, so the overwrite instant is f(P_{i+1}) + network delay, which is not
# known while the sets are being built. Build remote edges with policy "off".
#
#   "loose"  (default) the value survives iff d(P_{i+1}) >= r(C_j) -- the tie is
#            KEPT. Never discards a realizable ejld; and if the consumer in fact
#            latches the newer value, the true age is only smaller, so every DA_UB
#            (certification) stays sound.
#   "strict" d(P_{i+1}) > r(C_j): a write landing exactly at r(C_j) counts as
#            already visible. Much more aggressive on harmonic edges (every
#            comparison there is a tie) -- 10->10 @hp=300: 9.6e11 vs 5.4e8.
#   "off"    legacy behaviour (no floor).
FRESHNESS_POLICY = "loose"

# ---------------------------------------------------------------------------------
# DATA-AGE SEMANTICS
# ---------------------------------------------------------------------------------
# "sink" (DEFAULT since 09-14): DA = f(C_j) - s(P_i) -- source starts, the sink job
#     that consumes its value finishes. "the input was at most L old when the output
#     was COMPUTED".
# "next" (legacy, = Gunzel's full MDA): DA = f(C_{j+1}) - s(P_i) -- runs on to the
#     NEXT sink job, because the output stays the currently-effective one until it is
#     recomputed. "at any instant, the effective output rests on input at most L old".
#
# Why the switch exists at all: the compositional identity for a chain A_i->B_j->C_k
#     seg1 + seg2 = [whole chain] + [junction term]
# has junction term  f(B_{j+1}) - s(B_j) under "next"  -- spans TWO consecutive B
# jobs, so it is only bounded to [2Wb, 2Tb], and the two-sided tests must subtract
# 2W on the UB side and 2T on the LB side (that asymmetry is what made LB-side
# pruning structurally dead: the deduction 2*sum(T) ~ 2L never shrinks);
# whereas under "sink" it is  f(B_j) - s(B_j) = Wb  EXACTLY -- one job's own
# execution. Same constant on both sides, and the residual per-junction composition
# slack halves (2(T-W) -> (T-W); what is left is "max of a sum != sum of maxima",
# which is exactly what the pair-level analysis removes).
#
# NOT a free win: "sink" breaks the MRT = MDA equivalence (Gunzel ECRTS'23 is proved
# for the full definition) and answers a DIFFERENT requirement -- if the chain's L is
# specified AUTOSAR/Feiertag style (age of the data behind the currently-held output)
# then certifying under "sink" is NOT sound. Pick the one the requirement means.
DA_SEMANTICS = "sink"


@dataclass(frozen=True)
class DataEdge:
    """One data edge tau_p -> tau_c over horizon hp (jobs indexed from 0).
    Wp/Wc = WCET of the producer/consumer task (default the legacy uniform W).

    local: producer and consumer share an ECU, so the hand-off is a shared register
    and the freshness floor of `p_oldest` applies. Set local=False for an edge whose
    data crosses the network: there the consumer's copy is refreshed on FRAME
    ARRIVAL, so the overwrite instant is f(P_{i+1}) + network delay -- unknown while
    the sets are built, and applying the local bound would delete realizable ejlds."""
    Tp: int
    Tc: int
    hp: int
    Wp: float = W
    Wc: float = W
    local: bool = True

    @property
    def n_p(self) -> int:
        return self.hp // self.Tp

    @property
    def m_c(self) -> int:
        return self.hp // self.Tc

    def p_latest(self, j: int) -> int:
        """Newest timing-feasible producer for consumer j (r(P_i)+Wp < d(C_j)-Wc)."""
        return min(int(floor(((j + 1) * self.Tc - self.Wp - self.Wc) / self.Tp - EPS)),
                   self.n_p - 1)

    def p_oldest(self, j: int, policy: str = None) -> int:
        """Oldest producer job consumer j can still SEE -- LOCAL edges only.

        P_{i+1} overwrites the register when it finishes, at the latest at its own
        deadline d(P_{i+1}) = (i+2)*Tp; consumer j reads at its start, at the
        earliest r(C_j) = j*Tc. So P_i's value can still be in the register only if
        (i+2)*Tp >= r(C_j) ('>' under FRESHNESS_POLICY="strict"). No job-level
        dependency can rescue a violation -- P_{i+1} cannot be pushed past its own
        deadline. Note the bound is independent of the WCETs.

        Clamped at 0: reads of the PREVIOUS hyperperiod's producers are not modelled
        (the same t=0 boundary artifact already flagged for the GCL work), so the
        first few consumers get a slightly narrower window than steady state."""
        pol = FRESHNESS_POLICY if policy is None else policy
        if pol == "off" or not self.local:
            return 0
        num = j * self.Tc - 2 * self.Tp                  # want smallest i: i*Tp >=/> num
        i = (num // self.Tp + 1) if pol == "strict" else -((-num) // self.Tp)
        return max(0, i)


@dataclass(frozen=True)
class EJLD:
    """One edge JLD: reads[j] = index of the producer job consumer job j reads.

    Carries the three schedule-independent DA quantities (cached). The DA of
    consumer j's one-edge job chain runs from s(P_reads[j]) to f(C_{j+1});
    a producer shared by several consumers has ONE latest-start, bound by its
    earliest reader."""
    edge: DataEdge
    reads: tuple

    @cached_property
    def _ls(self):
        """{producer index -> its latest start}. A producer shared by several
        consumers has ONE latest start, bound by its EARLIEST reader."""
        Tp, Tc = self.edge.Tp, self.edge.Tc
        Wp, Wc = self.edge.Wp, self.edge.Wc
        first = {}
        for j, i in enumerate(self.reads):
            first.setdefault(i, j)                       # earliest reader of each producer
        return {i: min((i + 1) * Tp, (first[i] + 1) * Tc - Wc) - Wp
                for i in set(self.reads)}

    @cached_property
    def _chains(self):
        if DA_SEMANTICS == "sink":
            return self._chains_sink
        return self._chains_next

    @cached_property
    def _chains_sink(self):
        """((DA_UB_j, DA_LB_j) per consumer j) under DA = f(C_j) - s(P_i).

        UB: source starts at its release, sink finishes at its deadline.
        LB: DA(s) = EF(C_j; s) - s with EF(C_j; s) = max(r(C_j), s + Wp) + Wc is
            non-increasing in s, so the minimum over schedules sits at s = LS(P_i).
            Floor Wp + Wc = P_i and C_j back to back (only TWO jobs are involved
            here, unlike the three of the "next" semantics)."""
        Tp, Tc = self.edge.Tp, self.edge.Tc
        Wp, Wc = self.edge.Wp, self.edge.Wc
        ls = self._ls
        rows = []
        for j, i in enumerate(self.reads):
            da_ub = (j + 1) * Tc - i * Tp                 # d(C_j) - r(P_i)
            da_lb = max(j * Tc - ls[i], Wp) + Wc          # EF(C_j; LS) - LS
            rows.append((da_ub, da_lb))
        return tuple(rows)

    @cached_property
    def _chains_next(self):
        """((DA_UB_j, DA_LB_j) for every consumer j of this edge).

        DA_LB accounts for (user-caught corrections):
          * the next sink C_{j+1} must first wait for ITS OWN producer (per this
            ejld) before it can run, and
          * the schedule REPEATS every hyperperiod, so the last consumer's next
            sink is next-HP C_0 = this HP's C_0 shifted by exactly hp, and
          * the physical floor 3W (P_i -> C_j -> C_{j+1} execute back to back).
        If C_{j+1}'s producer IS the source P_i itself, they are coupled: pushing
        P_i later pushes C_{j+1} later too, flooring the age at 2W (+hp if wrapped)."""
        Tp, Tc, hp = self.edge.Tp, self.edge.Tc, self.edge.hp
        Wp, Wc = self.edge.Wp, self.edge.Wc
        m_c = self.edge.m_c
        ls = self._ls
        floor3 = Wp + 2 * Wc                             # P_i -> C_j -> C_{j+1} back to back
        rows = []
        for j, i in enumerate(self.reads):
            n = j + 1
            da_ub = (n + 1) * Tc - i * Tp                # d(C_n) - r(P_i), wrap via periodic ext.
            if n < m_c:                                  # next sink inside the HP
                istar = self.reads[n]
                cands = [n * Tc + Wc - ls[i], floor3]    # r(C_n)+Wc - LS_i ; physical floor
                if istar != i:
                    cands.append(istar * Tp + Wp + Wc - ls[i])   # C_n waits for its own producer
                da_lb = max(cands)
            else:                                        # wrap: next sink = next-HP C_0 (repeats)
                i0 = self.reads[0]
                cands = [hp + Wc - ls[i], floor3]        # hp + r(C_0)+Wc - LS_i
                if i0 != i:
                    cands.append(hp + i0 * Tp + Wp + Wc - ls[i])
                else:
                    cands.append(hp + Wp + Wc)           # coupled: f(C_0) >= s(P_i)+Wp+Wc
                da_lb = max(cands)
            rows.append((da_ub, da_lb))
        return tuple(rows)

    @cached_property
    def junc_span(self):
        """(junc_lb, junc_ub): per-ejld bounds on the junction term of the
        compositional identity, for this edge's CONSUMER task (= the junction task
        when this edge is the upstream side of a junction).

        Under DA_SEMANTICS="sink" the junction term is f(C_q) − s(C_q), i.e. the
        junction job's OWN execution, so it is the EXACT constant Wc — the interval
        collapses to a point and both sides of the two-sided test subtract the same
        thing. (This is the whole reason the "sink" semantics helps: under "next" the
        term spans two consecutive jobs and is only pinned to [2Wc, 2Tc].)

        Under DA_SEMANTICS="next" the term is f(C_{q+1}) − s(C_q) and this returns
        the per-ejld bounds below, which replace the generic [2·Wc, 2·Tc]
        (user's 08-04 insight): under this ejld,
        junction job C_q cannot start before its OWN producer finishes, so
            s(C_q)     ≥ ES_q  = max(r(C_q), r(P_reads[q]) + Wp)
            s(C_q)     ≤ LS_q  = d(C_q) − Wc
            f(C_{q+1}) ≥ EF_{q+1} = max(r(C_{q+1}), r(P_reads[q+1]) + Wp) + Wc
            f(C_{q+1}) ≤ d(C_{q+1})
        junc_ub = max_q [d(C_{q+1}) − ES_q]   (≤ 2Tc; fresh reads shrink it)
        junc_lb = min_q [EF_{q+1} − LS_q]     (≥ 2Wc; fresh reads raise it)
        The (last, next-HP-first) pair is included via periodic extension."""
        Tp, Tc, hp = self.edge.Tp, self.edge.Tc, self.edge.hp
        Wp, Wc = self.edge.Wp, self.edge.Wc
        m_c = self.edge.m_c
        if DA_SEMANTICS == "sink":
            return (Wc, Wc)                              # f(C_q) - s(C_q), exact
        lo, hi = float("inf"), 0.0
        for q in range(m_c):
            es_q = max(q * Tc, self.reads[q] * Tp + Wp)
            ls_q = (q + 1) * Tc - Wc
            if q + 1 < m_c:
                ef_n = max((q + 1) * Tc, self.reads[q + 1] * Tp + Wp) + Wc
                d_n = (q + 2) * Tc
            else:                                        # wrap to next-HP C_0
                ef_n = max(hp, hp + self.reads[0] * Tp + Wp) + Wc
                d_n = hp + Tc
            hi = max(hi, d_n - es_q)
            lo = min(lo, ef_n - ls_q)
        return (lo, hi)

    @cached_property
    def da_max_ub(self):
        return max(ub for ub, _ in self._chains)

    @cached_property
    def da_max_lb(self):
        return max(lb for _, lb in self._chains)

    @cached_property
    def da_min_lb(self):
        return min(lb for _, lb in self._chains)


def count_ejlds(edge: DataEdge) -> int:
    """|EJLD set| (order-preserving + feasible) without enumerating it."""
    lat = [edge.p_latest(j) for j in range(edge.m_c)]
    old = [edge.p_oldest(j) for j in range(edge.m_c)]
    dp = defaultdict(int)
    for i in range(old[0], lat[0] + 1):
        dp[i] += 1
    for j in range(1, edge.m_c):
        nd = defaultdict(int)
        for last, c in dp.items():
            for i in range(max(last, old[j]), lat[j] + 1):
                nd[i] += c
        dp = nd
    return sum(dp.values())


def build_ejld_set(edge: DataEdge, cap: int = 500_000) -> list:
    """Enumerate the EJLD set of one edge (order-preserving, timing-feasible).

    Explicit enumeration -- guarded by `cap` because non-harmonic edges over a large
    global HP have astronomically many ejlds (use a DP/histogram twin for those)."""
    n = count_ejlds(edge)
    if n > cap:
        raise ValueError(f"|EJLD|={n} > cap={cap} for edge {edge.Tp}->{edge.Tc} "
                         f"(hp={edge.hp}); needs the DP variant")
    lat = [edge.p_latest(j) for j in range(edge.m_c)]
    old = [edge.p_oldest(j) for j in range(edge.m_c)]
    out, reads = [], []

    def rec(j, last):
        if j == edge.m_c:
            out.append(EJLD(edge, tuple(reads)))
            return
        for i in range(max(last, old[j]), lat[j] + 1):
            reads.append(i)
            rec(j + 1, i)
            reads.pop()

    rec(0, 0)
    return out


@dataclass(frozen=True)
class Chain:
    """A cause-effect chain: task periods along the path, ids of its data edges (in
    path order), its DA bound L (convention: satisfied iff DA_max < L), and
    optionally the per-task WCETs (default: legacy uniform W)."""
    periods: tuple
    edge_ids: tuple
    L: float
    wcets: tuple = None

    @property
    def lb_const(self):
        """Junction correction of the LOWER bound: 2 * sum of junction periods."""
        return 2 * sum(self.periods[1:-1])

    @property
    def ub_const(self):
        """Junction correction of the UPPER bound: 2 * sum of junction WCETs."""
        if self.wcets is None:
            return 2 * W * (len(self.periods) - 2)
        return 2 * sum(self.wcets[1:-1])


def prune_edge_sets(edge_sets: dict, chains: list, iterate: bool = True) -> dict:
    """Framework step 3: drop every ejld that cannot appear in ANY gjld meeting all
    chain bounds. Test for ejld p on edge e, per chain E containing e:
        DA_max^LB(p) + sum_{e' in E, e'!=e} min_{p'} DA_min^LB(p') - lb_const >= L_E
    (even if every other edge takes its best-possible ejld, DA_max(E) already
    violates the bound under any schedule). iterate=True repeats to fixpoint:
    dropping ejlds can only raise other edges' set-minima -> strictly more (still
    sound) pruning."""
    sets = {e: list(ps) for e, ps in edge_sets.items()}
    while True:
        set_min = {e: (min(p.da_min_lb for p in ps) if ps else float("inf"))
                   for e, ps in sets.items()}
        changed = False
        for ch in chains:
            for e in ch.edge_ids:
                others = sum(set_min[e2] for e2 in ch.edge_ids if e2 != e)
                keep = [p for p in sets[e]
                        if p.da_max_lb + others - ch.lb_const < ch.L - EPS]
                if len(keep) != len(sets[e]):
                    changed = True
                    sets[e] = keep
        if not (changed and iterate):
            return sets


def gjld_impossible(gjld: dict, chains: list) -> bool:
    """gjld: {edge_id: EJLD}. True iff for some chain the LOWER bound on DA_max
    (best pivot) already reaches L -> no schedule of this gjld can meet it."""
    for ch in chains:
        picks = [gjld[e] for e in ch.edge_ids]
        smin = sum(p.da_min_lb for p in picks)
        bump = max(p.da_max_lb - p.da_min_lb for p in picks)     # strongest pivot
        if smin + bump - ch.lb_const >= ch.L - EPS:
            return True
    return False


def gjld_certified(gjld: dict, chains: list) -> bool:
    """True iff for EVERY chain the UPPER bound on DA_max is below L -> if this gjld
    is schedulable, all chain bounds are guaranteed."""
    return all(sum(gjld[e].da_max_ub for e in ch.edge_ids) - ch.ub_const
               < ch.L - EPS for ch in chains)


def gjld_impossible_junc(gjld: dict, chains: list) -> bool:
    """Junction-aware impossible test (user's 08-04 refinement): instead of the
    generic 2·T_k slack per junction, subtract the CHOSEN upstream ejld's
    junc_ub (≤ 2·T_k). Junction k sits at the consumer task of every non-last
    edge on the chain, so picks[:-1] contribute their junc_ub."""
    for ch in chains:
        picks = [gjld[e] for e in ch.edge_ids]
        juncs = sum(p.junc_span[1] for p in picks[:-1])
        smin = sum(p.da_min_lb for p in picks)
        bump = max(p.da_max_lb - p.da_min_lb for p in picks)
        if smin + bump - juncs >= ch.L - EPS:
            return True
    return False


def gjld_certified_junc(gjld: dict, chains: list) -> bool:
    """Junction-aware certified test: subtract the chosen upstream ejld's
    junc_lb (≥ 2·WCET_k) instead of the generic 2·WCET_k per junction."""
    for ch in chains:
        picks = [gjld[e] for e in ch.edge_ids]
        juncs = sum(p.junc_span[0] for p in picks[:-1])
        if sum(p.da_max_ub for p in picks) - juncs >= ch.L - EPS:
            return False
    return True


def count_singlechain(sets_in_order: list, chain: Chain):
    """(#total, #surviving, #certified) over the cartesian product of ONE chain's
    edge sets, via DP (no gjld enumeration). surviving = not impossible."""
    total = 1
    for ps in sets_in_order:
        total *= len(ps)

    # certified: convolve DA_max^UB, threshold L + ub_const
    Lu = chain.L + chain.ub_const
    dp = defaultdict(int)
    dp[0.0] = 1
    for ps in sets_in_order:
        h = defaultdict(int)
        for p in ps:
            h[p.da_max_ub] += 1
        nd = defaultdict(int)
        for s, c in dp.items():
            if s >= Lu - EPS:
                continue
            for v, k in h.items():
                nd[s + v] += c * k
        dp = nd
    certified = sum(c for s, c in dp.items() if s < Lu - EPS)

    # surviving: DP over (sum DA_min^LB, max pivot-delta); both grow monotonically,
    # so a state that already violates can be cut immediately.
    Ll = chain.L + chain.lb_const
    dp2 = defaultdict(int)
    dp2[(0.0, 0.0)] = 1
    for ps in sets_in_order:
        h = defaultdict(int)
        for p in ps:
            h[(p.da_min_lb, p.da_max_lb - p.da_min_lb)] += 1
        nd = defaultdict(int)
        for (s, d), c in dp2.items():
            for (v, dd), k in h.items():
                s2, d2 = s + v, max(d, dd)
                if s2 + d2 >= Ll - EPS:
                    continue
                nd[(s2, d2)] += c * k
        dp2 = nd
    surviving = sum(dp2.values())
    return total, surviving, certified


# --------------------------------------------------------------------------------
# DP twin: triple histograms for edges whose EJLD set is too large to enumerate.
# An ejld's fate under every test below depends ONLY on its triple
# (DA_max^UB, DA_max^LB, DA_min^LB), so counting per triple loses nothing.
# --------------------------------------------------------------------------------

def ejld_hist(ejlds: list) -> dict:
    """{(DA_max^UB, DA_max^LB, DA_min^LB): count} aggregated from an explicit set."""
    h = defaultdict(int)
    for p in ejlds:
        h[(p.da_max_ub, p.da_max_lb, p.da_min_lb)] += 1
    return dict(h)


def _edge_triple_histogram_sink(edge: DataEdge) -> dict:
    """DP twin of ejld_hist(build_ejld_set(edge)) under DA_SEMANTICS="sink".

    Far simpler than the "next" variant: chain j depends only on reads[j] and on
    LS(reads[j]), and LS of a producer is fixed by its FIRST reader — so chain j
    settles the instant consumer j chooses, there is no pending chain and no wrap.
        state = (last read, LS of that producer's group, running maxUB/maxLB/minLB)"""
    Tp, Tc = edge.Tp, edge.Tc
    Wp, Wc = edge.Wp, edge.Wc
    dp = defaultdict(int)
    for i in range(edge.p_oldest(0), edge.p_latest(0) + 1):
        ls = min((i + 1) * Tp, Tc - Wc) - Wp             # consumer 0 is i's first reader
        ub = Tc - i * Tp
        lb = max(-ls, Wp) + Wc                           # j = 0
        dp[(i, ls, ub, lb, lb)] += 1
    for j in range(1, edge.m_c):
        lat, old = edge.p_latest(j), edge.p_oldest(j)
        nd = defaultdict(int)
        for (last, ls_last, mub, mlb, mnlb), cnt in dp.items():
            for i in range(max(last, old), lat + 1):
                # a NEW producer's LS is set by consumer j (its first reader)
                ls_i = ls_last if i == last else min((i + 1) * Tp,
                                                     (j + 1) * Tc - Wc) - Wp
                ub = (j + 1) * Tc - i * Tp
                lb = max(j * Tc - ls_i, Wp) + Wc
                nd[(i, ls_i, max(mub, ub), max(mlb, lb), min(mnlb, lb))] += cnt
        dp = nd
    hist = defaultdict(int)
    for (_i, _ls, mub, mlb, mnlb), cnt in dp.items():
        hist[(mub, mlb, mnlb)] += cnt
    return dict(hist)


def edge_triple_histogram(edge: DataEdge) -> dict:
    """Same histogram as ejld_hist(build_ejld_set(edge)) but WITHOUT enumeration.

    DP over consumers. Because chain j's DA_LB depends on the NEXT consumer's read
    (and the last, wrapped chain on reads[0]), chain j is settled when consumer
    j+1's read is chosen, and the state carries reads[0]:
        state = (i0, last read, LS of last group, running maxUB/maxLB/minLB)
    Prefixes with identical state merge, so the cost stays polynomial while the
    counted set can be astronomical. Verified bucket-identical to the explicit
    enumeration (see __main__ / verify script)."""
    if DA_SEMANTICS == "sink":
        return _edge_triple_histogram_sink(edge)
    Tp, Tc, hp = edge.Tp, edge.Tc, edge.hp
    Wp, Wc = edge.Wp, edge.Wc
    m_c = edge.m_c
    floor3 = Wp + 2 * Wc
    INF = float("inf")
    # bootstrap: consumer 0 chooses; its own chain stays pending
    dp = defaultdict(int)
    for i in range(edge.p_oldest(0), edge.p_latest(0) + 1):
        ls0 = min((i + 1) * Tp, Tc - Wc) - Wp            # first reader is consumer 0
        dp[(i, i, ls0, 0.0, 0.0, INF)] += 1
    # consumers 1..m_c-1: choosing read i settles chain j-1 (source = last, next sink C_j)
    for j in range(1, m_c):
        lat = edge.p_latest(j)
        old = edge.p_oldest(j)
        nd = defaultdict(int)
        for (i0, last, ls_last, mub, mlb, mnlb), cnt in dp.items():
            for i in range(max(last, old), lat + 1):
                ub = (j + 1) * Tc - last * Tp
                cands = [j * Tc + Wc - ls_last, floor3]
                if i != last:
                    cands.append(i * Tp + Wp + Wc - ls_last)
                lb = max(cands)
                ls_i = ls_last if i == last else min((i + 1) * Tp, (j + 1) * Tc - Wc) - Wp
                key = (i0, i, ls_i, max(mub, ub), max(mlb, lb), min(mnlb, lb))
                nd[key] += cnt
        dp = nd
    # finalize: settle the wrapped chain of the LAST consumer (next sink = next-HP C_0)
    hist = defaultdict(int)
    for (i0, last, ls_last, mub, mlb, mnlb), cnt in dp.items():
        ub = (m_c + 1) * Tc - last * Tp
        cands = [hp + Wc - ls_last, floor3]
        if i0 != last:
            cands.append(hp + i0 * Tp + Wp + Wc - ls_last)
        else:
            cands.append(hp + Wp + Wc)
        lb = max(cands)
        hist[(max(mub, ub), max(mlb, lb), min(mnlb, lb))] += cnt
    return dict(hist)


def prune_edge_hists(edge_hists: dict, chains: list, iterate: bool = True) -> dict:
    """Step-A edge pruning on triple histograms (bucket-level twin of
    prune_edge_sets: a bucket's fate depends only on its DA_max^LB)."""
    hs = {e: dict(h) for e, h in edge_hists.items()}
    while True:
        set_min = {e: (min(k[2] for k in h) if h else float("inf"))
                   for e, h in hs.items()}
        changed = False
        for ch in chains:
            for e in ch.edge_ids:
                others = sum(set_min[e2] for e2 in ch.edge_ids if e2 != e)
                drop = [k for k in hs[e]
                        if k[1] + others - ch.lb_const >= ch.L - EPS]
                if drop:
                    changed = True
                    for k in drop:
                        del hs[e][k]
        if not (changed and iterate):
            return hs


def count_singlechain_hist(hists_in_order: list, chain: Chain):
    """(#total, #surviving, #certified) for ONE chain from triple histograms
    (histogram twin of count_singlechain)."""
    total = 1
    for h in hists_in_order:
        total *= sum(h.values())

    Lu = chain.L + chain.ub_const                    # certified: sum UB < L + ub_const
    dp = {0.0: 1}
    for h in hists_in_order:
        ub_h = defaultdict(int)
        for (ub, _mlb, _mn), c in h.items():
            ub_h[ub] += c
        nd = defaultdict(int)
        for s, c in dp.items():
            if s >= Lu - EPS:
                continue
            for v, k in ub_h.items():
                nd[s + v] += c * k
        dp = nd
    certified = sum(c for s, c in dp.items() if s < Lu - EPS)

    Ll = chain.L + chain.lb_const                    # surviving: sum minLB + max delta < L + lb_const
    dp2 = {(0.0, 0.0): 1}
    for h in hists_in_order:
        pair_h = defaultdict(int)
        for (_ub, mlb, mn), c in h.items():
            pair_h[(mn, mlb - mn)] += c
        nd = defaultdict(int)
        for (s, d), c in dp2.items():
            for (v, dd), k in pair_h.items():
                s2, d2 = s + v, max(d, dd)
                if s2 + d2 >= Ll - EPS:
                    continue
                nd[(s2, d2)] += c * k
        dp2 = nd
    surviving = sum(dp2.values())
    return total, surviving, certified


if __name__ == "__main__":
    # The anchors below ((60,42,3) etc.) are the LEGACY-semantics reference values
    # from the 07-28 slides, so this self-test runs at DA_SEMANTICS="next". The
    # "sink" semantics has its own ground-truth battery: it is checked against
    # exhaustive schedule enumeration, not against fixed anchors.
    DA_SEMANTICS = "next"

    # --- Example 1: the shared-producer example (Tp=Tc=20, hp=40) ---------------
    e = DataEdge(20, 20, 40)
    print("edge 20->20, hp=40:")
    for p in build_ejld_set(e):
        print(f"  reads={p.reads}: DA_max^UB={p.da_max_ub:g} "
              f"DA_max^LB={p.da_max_lb:g} DA_min^LB={p.da_min_lb:g}")
    both = EJLD(e, (0, 0))
    assert (both.da_max_ub, both.da_max_lb, both.da_min_lb) == (60, 42, 3)   # user's 42
    other = EJLD(e, (0, 1))
    assert (other.da_max_ub, other.da_max_lb, other.da_min_lb) == (40, 4, 4)

    # --- Example 2: slide-style edge, 3 producers / 2 consumers -----------------
    e2 = DataEdge(20, 30, 60)
    s2 = build_ejld_set(e2)
    print(f"\nedge 20->30, hp=60: {len(s2)} feasible ejlds "
          "(raw order-preserving = 6; {C1<-A3,...} infeasible)")
    for p in s2:
        print(f"  reads={p.reads}: UB={p.da_max_ub:g} maxLB={p.da_max_lb:g} "
              f"minLB={p.da_min_lb:g}")

    # --- Example 3: one chain tau1->tau2->tau3, periods (10,20,40), hp=40 -------
    periods = (10, 20, 40)
    hp = 40
    sets = {0: build_ejld_set(DataEdge(10, 20, hp)),
            1: build_ejld_set(DataEdge(20, 40, hp))}
    print(f"\nchain {periods}, hp={hp}, raw |EJLD| = "
          f"{len(sets[0])} x {len(sets[1])} = {len(sets[0]) * len(sets[1])}")
    for alpha in (2.0, 1.5, 1.2, 1.0, 0.8):
        L = alpha * sum(periods)
        ch = Chain(periods, (0, 1), L)
        pruned = prune_edge_sets(sets, [ch])
        t, sur, cert = count_singlechain([pruned[0], pruned[1]], ch)
        assert cert <= sur <= t
        print(f"  alpha={alpha:>4}: L={L:>5g}  after edge-prune "
              f"{len(pruned[0])}x{len(pruned[1])}={t:>3}  surviving={sur:>3}  "
              f"certified={cert:>3}")
