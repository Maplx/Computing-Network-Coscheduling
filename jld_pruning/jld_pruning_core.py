"""Core machinery for the single-chain compositional JLD pruning experiments.

Shared by jld_pruning_harmonic.py, jld_pruning_nonharmonic.py, jld_pruning_plot.py
and jld_pruning_waters.py -- this module holds no experiment of its own, just the
counting engine. (It is period-agnostic; `run(period_fn=...)` picks the path.)

Implemented EXACTLY following the slides' procedure:
  (slide 8)  per edge, min-MDA pattern p_e^min = each consumer reads P^latest
             (newest timing-feasible producer); MDA_min(e) = MDA-hat(e, p_e^min).
  (slide 8)  per-edge budget  B_e = L_E - sum_{e'!=e} MDA_min(e').
  (slide 9)  per consumer C_j: window [P^oldest(C_j), P^latest(C_j)], where
             P^latest = newest feasible producer, P^oldest = oldest producer that
             still keeps the age under B_e. Optional consumers get a 'None' option
             appended at the top (read nothing). Impossible -> None forced.
  (gen)      per-edge candidate patterns = order-preserving sequences within those
             windows (producer indices non-decreasing along consumers).
  (slide 10) combine + keep only combinations with  sum_e MDA-hat(e, p_e) < L_E.

The per-edge candidate count is built as a histogram over MDA-hat values (no
enumeration of the huge pattern sets); the combination-level count is the
convolution of those histograms thresholded at L_E.

Task structure: path T0->...->T_{N-1}, periods follow a tent over {10,20,40,80}
(exponent triangle 0,1,2,3,2,1,...), so every edge has q=2 and per-edge job
counts stay <=8 (HP=80). Cause-effect chain = the full path; L_E = alpha*sum(periods).

MDA-hat(e, p_e) = max over consumers reading a producer of d(C_j)-r(P_{i(j)}).
Feasibility (slide 8): r(P_i)+W < d(C_j)-W   (W=1).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

# this file lives in <repo>/jld_pruning/ ; add <repo> so multirate_dag* import
_ROOT = _Path(__file__).resolve().parent.parent
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))

from collections import defaultdict
from functools import reduce
from math import floor, gcd

from multirate_dag.models import MultiRateTask
from multirate_dag.generation import _build_base, _interaction_groups

EPS = 1e-9
W = 1.0
LEVELS = [10, 20, 40, 80]
TENT = [0, 1, 2, 3, 2, 1]
HP = 80
NS = list(range(5, 16))
ALPHAS = [1.0, 0.7, 0.5, 0.4, 0.3, 0.2]
INF = float("inf")

# --- consumer-classification policy (SWAPPABLE — the user may revisit this) -----------
# Decides, per consumer C_j, whether it "reads" (mandatory) or "reads nothing"
# (impossible). The whole downstream pipeline (edge_histogram / mda_min_edge /
# homog_*) only reads the (mandatory, impossible) flags, so changing the model =
# changing classify_consumer() / this constant ONLY.
#
#   "feasible"   (default, current model): a consumer reads iff a timing-feasible
#                producer exists (slide-8 test on its DEADLINE). NO optional category.
#                impossible  <=>  for all i: r(P_i)+Wp > d(C_j)-Wc   (nothing readable).
#                Rationale: C_j executes in [release, deadline] and reads the freshest
#                producer done by its DEADLINE, so feasibility (deadline-based) is the
#                gate. (This fixes the bug where small-HP boundary consumers were judged
#                "optional" -> read None -> whole-edge min-MDA collapsed to 0.)
#   "guaranteed" (LEGACY, kept for rollback/comparison): mandatory only if a producer is
#                GUARANTEED done before the consumer's RELEASE (d(P_i) <= r(C_j));
#                feasible-but-not-guaranteed = optional (may read OR read None). This is
#                the version that under-counts data age at small HP.
CONSUMER_POLICY = "feasible"


def lcm_list(xs):
    return reduce(lambda a, b: a * b // gcd(a, b), xs)


def periods_for(n):
    return [LEVELS[TENT[i % len(TENT)]] for i in range(n)]


def tent_periods(n):
    """Harmonic tent path over {10,20,40,80} (default). Returns (periods, HP)."""
    return periods_for(n), HP


def cycle_periods(n, pool):
    """Cycle a period pool along the path. Returns (periods, HP=lcm of used periods)."""
    pers = [pool[i % len(pool)] for i in range(n)]
    return pers, lcm_list(sorted(set(pers)))


def rtas_arrangement_count(per, psi0=False):
    """RTAS'20 candidate count, faithful to the paper's eqs 11-16.

    For each data edge (Tx <= Ty): the super-period SP = lcm(Tx,Ty) contains
    SP/Ty slow jobs. Each slow job s interacts (eqs 11-12, activation-window
    overlap) with Q_s fast jobs, where Q_s in {q, q+1} for non-harmonic. The
    per-super-period permutation count is the PRODUCT over those slow jobs
        perm_SP = ∏_s (Q_s+1)(Q_s+2)/2        (eqs 14, 16; full, psi included)
    (or ∏_s (Q_s+1) for psi0). Harmonic = 1 slow job per SP => (q+1)(q+2)/2.
    This is the homogeneous (across super-periods) candidate count; the whole-HP
    count multiplies edges (eq 17 with the homogeneous reduction of Sec. V-B).

    NOTE: replaces an earlier min-q approximation that applied ONE arrangement to
    all slow jobs (it under-counted non-harmonic edges with varying Q_s)."""
    total = 1
    for Tp, Tc in zip(per, per[1:]):
        Tf, Ts = int(round(min(Tp, Tc))), int(round(max(Tp, Tc)))
        sp = Tf * Ts // gcd(Tf, Ts)
        tasks = [MultiRateTask("F", 1.0, 1.0, Tf), MultiRateTask("S", 1.0, 1.0, Ts)]
        _, _, jbt = _build_base(tasks, sp)                  # 2-task HP = super-period
        fj = sorted(jbt["F"], key=lambda n: n.offset)
        sj = sorted(jbt["S"], key=lambda n: n.offset)
        edge = 1
        for g in _interaction_groups(fj, sj, Tf, Ts):       # one group per slow job in SP
            q = len(g)
            if q:
                edge *= (q + 1) if psi0 else (q + 1) * (q + 2) // 2
        total *= edge
    return total


def classify_consumer(rC, dC, Tp, Dp, n_p, policy=None, Wp=W, Wc=W):
    """One consumer's (p_latest, mandatory, impossible). SWAPPABLE via `policy`
    (see CONSUMER_POLICY). p_latest = newest timing-feasible producer index
    (slide-8: r(P_i)+Wp < d(C_j)-Wc); impossible = no feasible producer at all."""
    policy = policy or CONSUMER_POLICY
    p_latest = min(int(floor((dC - Wp - Wc) / Tp - EPS)), n_p - 1)     # newest feasible
    impossible = p_latest < 0
    if policy == "guaranteed":                                        # LEGACY split
        guar = int(floor((rC - Dp) / Tp + EPS))                       # guaranteed-done producer
        mandatory = (not impossible) and guar >= 0                    # else -> optional
    else:                                                             # "feasible" (default)
        mandatory = not impossible                                    # read iff feasible; no optional
    return p_latest, mandatory, impossible


def consumer_specs(Tp, Tc, hp, policy=None):
    """Per consumer: (dC, P^latest, mandatory, impossible) flags (alpha-independent).
    Classification rule is swappable via `policy` / CONSUMER_POLICY."""
    Dp, Dc = Tp, Tc
    n_p, m_c = hp // Tp, hp // Tc
    specs = []
    for j in range(m_c):
        rC, dC = j * Tc, j * Tc + Dc
        p_latest, mandatory, impossible = classify_consumer(rC, dC, Tp, Dp, n_p, policy)
        specs.append((dC, p_latest, mandatory, impossible))
    return specs, n_p


def mda_min_edge(specs, Tp):
    """MDA-hat of the min-MDA pattern: each consumer reads P^latest (optional->None)."""
    best = 0
    for dC, p_latest, mandatory, _impossible in specs:
        if mandatory:
            best = max(best, dC - p_latest * Tp)
    return best


def edge_histogram(specs, Tp, B_e):
    """{ MDA-hat value : #order-preserving patterns } within the budget windows.

    Per consumer window = [P^oldest, P^latest]; P^oldest = smallest producer index
    i with age (dC - i*Tp) < B_e. Optional consumers may also read None."""
    dp = defaultdict(int)
    dp[(-1, 0)] = 1                                  # (last producer index, running max age)
    for dC, p_latest, mandatory, impossible in specs:
        if B_e == INF:
            p_oldest = 0
        else:
            p_oldest = max(0, int(floor((dC - B_e) / Tp + EPS)) + 1)
        nd = defaultdict(int)
        for (last, mx), cnt in dp.items():
            if impossible:
                nd[(last, mx)] += cnt
                continue
            if not mandatory:                        # optional: read None (top of window)
                nd[(last, mx)] += cnt
            a = max(p_oldest, 0 if last < 0 else last)   # budget floor + order-preserving
            for i in range(a, p_latest + 1):
                age = dC - i * Tp
                nd[(i, max(mx, age))] += cnt
        dp = nd
    hist = defaultdict(int)
    for (last, mx), cnt in dp.items():
        hist[mx] += cnt
    return dict(hist)


def best_edge_histogram(specs, Tp, Tc, W=W):
    """{ best-case edge MDA value : #order-preserving patterns }, over the SAME pattern
    space as edge_histogram but using the per-edge CONSISTENT best-case data age.

    Data age of a (consumer C, producer P) read = (consumer finish) − (producer start),
    minimised over schedules where both obey their [release, deadline] windows + precedence
    and EXECUTION TIMES count (producer & consumer WCET = W). The minimum is obtained by
    producing as LATE as possible; but all consumers reading the SAME producer share ONE
    producer finish time f_P, bound by the EARLIEST reader (so it can still execute):
        f_P = min( d_{P_i},  d_{C_first} − W ),   clamped to ≥ r_{P_i} + W
        DA_best(C) = max(r_C − f_P, 0) + 2W        ( ≥ 2W = producer + consumer execution )
    The edge value is the max over its consumers. Order-preserving ⇒ the consumers reading
    one producer are contiguous, so the first (earliest-deadline) one sets f_P. Since
    DA_best ≤ DA_worst, the resulting count (Σ < L_E) is ≥ the worst-case (sufficient) one
    -> a NECESSARY filter. (Per-edge consistent; cross-edge job-sharing — a job that is a
    consumer of one edge and producer of the next — is NOT modelled; that needs a full
    job-DAG best-case timing analysis.)"""
    dp = defaultdict(int)
    dp[(-1, 0, 0)] = 1                # (last producer idx, current group's f_P, running max DA)
    for dC, p_latest, mandatory, impossible in specs:
        rC = dC - Tc
        nd = defaultdict(int)
        for (last, fP, mx), cnt in dp.items():
            if impossible:
                nd[(last, fP, mx)] += cnt
                continue
            if not mandatory:                        # optional: read None (no age)
                nd[(last, fP, mx)] += cnt
            a = 0 if last < 0 else last               # order-preserving
            for i in range(a, p_latest + 1):
                if i == last:
                    f = fP                            # same producer group: shared finish
                else:
                    f = min((i + 1) * Tp, dC - W)     # new group: earliest reader binds f_P
                    f = max(f, i * Tp + W)            # >= producer earliest finish
                da = max(rC - f, 0) + 2 * W
                nd[(i, f, max(mx, da))] += cnt
        dp = nd
    hist = defaultdict(int)
    for (last, fP, mx), cnt in dp.items():
        hist[mx] += cnt
    return dict(hist)


def homog_edge_histogram(specs, Tp, Tc, hp, B_e):
    """{ MDA-hat value : #homogeneous patterns } — the SP-periodic SUBSET of the
    heterogeneous patterns edge_histogram enumerates over the SAME `specs`/`hp`.

    A *homogeneous* pattern repeats every super-period SP = lcm(Tp,Tc), so it is
    fully determined by ONE super-period's reads, replicated. We therefore count the
    order-preserving reads of a single STEADY-STATE super-period block of consumers
    (the 2nd block, which already has a full super-period of producers behind it, so
    every consumer is mandatory — no 'read nothing'), with the wrap constraint
    `i_last ≤ i_first + n_SP` so the periodic extension stays order-preserving. The
    ages are the steady-state data ages (identical across blocks), exactly the ages
    edge_histogram records for those same consumers. Hence this is a bucket-wise
    subset of the heterogeneous histogram ⇒ after any Σ<L filter the homogeneous
    count is guaranteed ≤ the heterogeneous count.

    When the HP holds only ONE super-period of this edge (K = 1) there is no
    repetition to constrain, so homogeneous == heterogeneous and we return the
    heterogeneous histogram directly.
    """
    Tp = int(round(Tp)); Tc = int(round(Tc))
    SP = Tp * Tc // gcd(Tp, Tc)
    m_SP, n_SP = SP // Tc, SP // Tp
    m = len(specs)
    K = m // m_SP if m_SP else 0
    if K <= 1:
        return edge_histogram(specs, Tp, B_e)            # single block: homog == hetero

    block = specs[m_SP:2 * m_SP]                          # one steady-state super-period

    def p_oldest(dC):
        return 0 if B_e == INF else max(0, int(floor((dC - B_e) / Tp + EPS)) + 1)

    hist = defaultdict(int)
    dC0, pl0 = block[0][0], block[0][1]
    for i0 in range(p_oldest(dC0), pl0 + 1):             # fix first read (handles the wrap)
        states = {(i0, dC0 - i0 * Tp): 1}                # (last producer idx, running max age)
        for p in range(1, m_SP):
            dC, pl = block[p][0], block[p][1]
            cap = i0 + n_SP                               # wrap: i_p ≤ i_first + n_SP
            nd = defaultdict(int)
            for (last, mx), cnt in states.items():
                a, b = max(p_oldest(dC), last), min(pl, cap)
                for i in range(a, b + 1):
                    age = dC - i * Tp
                    nd[(i, max(mx, age))] += cnt
            states = nd
        for (_last, mx), cnt in states.items():
            hist[mx] += cnt
    return dict(hist)


def homog_mda_min(specs, Tp, Tc, hp):
    """Smallest achievable max-age of a homogeneous pattern (all phases freshest)."""
    h = homog_edge_histogram(specs, Tp, Tc, hp, INF)
    return min(h) if h else 0


def convolve_count_below(hists, L):
    """#combinations (one pattern per edge) with sum of MDA-hat < L."""
    dp = {0: 1}
    for h in hists:
        nd = defaultdict(int)
        for s, c in dp.items():
            if s >= L:
                continue
            for v, cnt in h.items():
                nd[s + v] += c * cnt
        dp = nd
    return sum(c for s, c in dp.items() if s < L - EPS)


def run(period_fn=tent_periods, ns=None):
    rows = []
    for n in (ns or NS):
        per, hp = period_fn(n)
        edges = [(per[i], per[i + 1]) for i in range(n - 1)]
        sum_per = sum(per)
        specs = [consumer_specs(Tp, Tc, hp) for Tp, Tc in edges]   # (specs, n_p)
        mins = [mda_min_edge(s, Tp) for (s, _), (Tp, _) in zip(specs, edges)]
        sum_min = sum(mins)

        rtas = rtas_arrangement_count(per, psi0=False)   # REAL enumeration (no formula)

        # raw JLD (no budget, B=inf) -- per-edge full feasibility-respecting space
        raw_hists = [edge_histogram(s, Tp, INF) for (s, _), (Tp, _) in zip(specs, edges)]
        rawjld = 1
        for h in raw_hists:
            rawjld *= sum(h.values())

        comp = {}
        for a in ALPHAS:
            L = a * sum_per
            hists = []
            for (s, _), (Tp, _), mn in zip(specs, edges, mins):
                B_e = L - (sum_min - mn)             # slide 8 budget (single chain)
                hists.append(edge_histogram(s, Tp, B_e))
            comp[a] = convolve_count_below(hists, L)
        rows.append(dict(n=n, edges=len(edges), hp=hp, sum_per=sum_per,
                         rtas=rtas, rawjld=rawjld, comp=comp))
    return rows
