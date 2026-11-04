"""antichain.py -- ALL minimal certified graph JLDs of a (multi-chain, DAG) instance
without enumerating graph JLDs.  Companion write-up: ANTICHAIN.md.

Semantics (user decisions 09-16 / 09-21):
  * floor reads   : a job-level dependency is a freshness LOWER BOUND -- the consumer
                    starts after the designated producer has finished; if the register
                    happens to hold a fresher value the consumer may read it (age only
                    shrinks).  No "not yet overwritten" constraint.  (= Becker RTCSA'16)
  * one hyperperiod from t = 0, no history; a consumer with an empty window reads the
    initial value.  `boundary="vacuous"` (default, user's convention): a chain that
    passes through such a job carries no age requirement.  `boundary="unbounded"`:
    the initial value is infinitely old, such a chain can never be certified.
  * certificate   : chain c, sink job m, composed source src_c(m) (follow the reads of
                    the chain's edges backwards).  Worst age over every deadline-feasible
                    realization = d(m) - r(src).  CERTIFIED iff d(m) - r(src) < L_c for
                    every sink of every chain  <=>  src_c(m) >= theta_{c,m}, an INDEX
                    THRESHOLD.  Exact for chains starting at a DAG source with C <= T;
                    a sound sufficient condition otherwise (see ANTICHAIN.md Sec. 6).

Order: g <= h iff every read of h is at least as fresh as in g (product order over
all (edge, consumer) reads).  CERT is an up-set, REAL (deadline-feasible under floor
semantics, with or without CU contention / GCL) is a down-set, hence

    exists certified & realizable gjld  <=>  some MINIMAL certified gjld is realizable.

The minimal certified gjlds form an antichain; this module lists them:

  Phase 0  thresholds theta_{c,m}, floors Lambda_c (composed window lower bounds).
  Phase 1  requirement propagation backwards over the task DAG (reverse topological
           order).  Every consumer read is either PINNED (max(window floor, previous
           read)) or a CARRIER of some chain's requirement placed above the pinned
           position; carriers are the only branching, filtered by a necessary
           tightness condition.  Chains whose source is the edge's producer force the
           read to the requirement itself (F = identity there).
  Phase 2  exact tightness check: a candidate is kept iff it is certified and every
           legal one-step-staler move of a single read breaks some chain.
Output-polynomial: O(J * w * |chains|) per candidate, J = #jobs, w = window width.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import itertools
import math
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from cosynth import Instance
from envelope import windows_of

NEG = -10 ** 9          # "infinitely old" composed source (boundary="unbounded")
POS = 10 ** 9           # "vacuous" composed source (boundary="vacuous"): satisfies everything


# =============================================================================
# Phase 0: structure, thresholds, floors
# =============================================================================
def topo_order(inst: Instance) -> List[int]:
    n = len(inst.per)
    indeg = [0] * n
    succ = defaultdict(list)
    for p, c in inst.edges:
        succ[p].append(c)
        indeg[c] += 1
    order, q = [], [t for t in range(n) if indeg[t] == 0]
    while q:
        t = q.pop()
        order.append(t)
        for c in succ[t]:
            indeg[c] -= 1
            if indeg[c] == 0:
                q.append(c)
    assert len(order) == n, "task graph has a cycle"
    return order


def chains_through(inst: Instance) -> Dict[int, List[Tuple[int, int]]]:
    """edge e -> [(chain index ci, position q)] with path[q-1] -> path[q] == edges[e]."""
    emap = inst.edge_index()
    out = defaultdict(list)
    for ci, (path, _L) in enumerate(inst.chains):
        for q in range(1, len(path)):
            out[emap[(path[q - 1], path[q])]].append((ci, q))
    return out


def thresholds(inst: Instance) -> List[Dict[int, int]]:
    """Per chain: {sink job m: theta} with theta >= 1 (theta <= 0 is no requirement).
    theta = floor((d(m) - L) / T_src) + 1  <=>  src * T_src > d(m) - L  <=>  d(m) - r(src) < L."""
    out = []
    for path, L in inst.chains:
        t_src, t_snk = path[0], path[-1]
        T_src, T_snk = inst.per[t_src], inst.per[t_snk]
        d = {}
        for m in range(inst.n_jobs(t_snk)):
            theta = math.floor(((m + 1) * T_snk - L) / T_src) + 1
            if theta >= 1:
                d[m] = theta
        out.append(d)
    return out


def floors(inst: Instance, windows, boundary="vacuous") -> List[Dict[Tuple[int, int], int]]:
    """Lambda_c(t, j): lower bound on the composed source index of job (t, j) along
    chain c under ANY gjld (compose the window floors).  Broken floor path: 0 under
    "vacuous" (F is either finite >= 0 or vacuous), NEG under "unbounded"."""
    emap = inst.edge_index()
    out = []
    for path, _L in inst.chains:
        lam = {}
        for j in range(inst.n_jobs(path[0])):
            lam[(path[0], j)] = j
        for q in range(1, len(path)):
            e = emap[(path[q - 1], path[q])]
            for l in range(inst.n_jobs(path[q])):
                lo, _hi = windows[e][l]
                if lo is None:
                    lam[(path[q], l)] = 0 if boundary == "vacuous" else NEG
                else:
                    v = lam[(path[q - 1], lo)]
                    lam[(path[q], l)] = v if v != NEG else NEG
        out.append(lam)
    return out


def ceilings(inst: Instance, windows, boundary="vacuous") -> List[Dict[Tuple[int, int], int]]:
    """H_c(t, j): the FRESHEST composed source job (t, j) can have along chain c
    (compose the window ceilings).  A read of a job with an empty window: POS under
    "vacuous" (satisfies any requirement), NEG under "unbounded" (satisfies none)."""
    emap = inst.edge_index()
    out = []
    for path, _L in inst.chains:
        H = {}
        for j in range(inst.n_jobs(path[0])):
            H[(path[0], j)] = j
        for q in range(1, len(path)):
            e = emap[(path[q - 1], path[q])]
            for l in range(inst.n_jobs(path[q])):
                _lo, hi = windows[e][l]
                if hi is None:
                    H[(path[q], l)] = POS if boundary == "vacuous" else NEG
                else:
                    H[(path[q], l)] = H[(path[q - 1], hi)]
        out.append(H)
    return out


def strict_pair(inst: Instance, windows, ci, t, a, b) -> bool:
    """Necessary condition for jobs a < b of task t to have DIFFERENT composed
    sources along chain ci: walking up the chain, the stalest read of a must stay
    strictly below the freshest read of b at every level (equal reads at any level
    force equal sources).  Conservative (True) when an empty window is met."""
    path, _L = inst.chains[ci]
    emap = inst.edge_index()
    q = path.index(t)
    while q > 0:
        e = emap[(path[q - 1], path[q])]
        lo_a, _ = windows[e][a]
        _, hi_b = windows[e][b]
        if lo_a is None or hi_b is None:
            return True
        a, b = lo_a, hi_b
        if a >= b:
            return False
        q -= 1
    return True


# =============================================================================
# Evaluation of one gjld (used by Phase 2 and by the brute force)
# =============================================================================
def compose_sources(inst: Instance, sigma, boundary="vacuous"):
    """F[ci][(t, j)] = composed source index of job (t, j) along chain ci
    (identity at the chain's source task; POS = vacuous, NEG = unbounded)."""
    emap = inst.edge_index()
    F = []
    broken = POS if boundary == "vacuous" else NEG
    for path, _L in inst.chains:
        f = {}
        for j in range(inst.n_jobs(path[0])):
            f[(path[0], j)] = j
        for q in range(1, len(path)):
            e = emap[(path[q - 1], path[q])]
            for l in range(inst.n_jobs(path[q])):
                r = sigma[e][l]
                f[(path[q], l)] = broken if r is None else f[(path[q - 1], r)]
        F.append(f)
    return F


def requirements(inst: Instance, sigma, thr) -> List[Dict[Tuple[int, int], int]]:
    """Theta[ci][(t, j)] = max threshold of the sinks of chain ci whose path passes
    through job (t, j) (backward propagation along the reads)."""
    emap = inst.edge_index()
    out = []
    for ci, (path, _L) in enumerate(inst.chains):
        th = {(path[-1], m): v for m, v in thr[ci].items()}
        for q in range(len(path) - 1, 0, -1):
            e = emap[(path[q - 1], path[q])]
            for l in range(inst.n_jobs(path[q])):
                v = th.get((path[q], l))
                if v is None:
                    continue
                r = sigma[e][l]
                if r is None:
                    continue                          # chain broken here: requirement vanishes / fails
                key = (path[q - 1], r)
                if th.get(key, 0) < v:
                    th[key] = v
        out.append(th)
    return out


def certified(inst: Instance, sigma, thr, boundary="vacuous", F=None) -> bool:
    if F is None:
        F = compose_sources(inst, sigma, boundary)
    for ci, (path, _L) in enumerate(inst.chains):
        for m, theta in thr[ci].items():
            if F[ci][(path[-1], m)] < theta:          # POS passes, NEG fails
                return False
    return True


def legal_decrement(windows, sigma, e, l) -> bool:
    j = sigma[e][l]
    if j is None:
        return False
    lo, _hi = windows[e][l]
    if j - 1 < lo:
        return False
    for l2 in range(l - 1, -1, -1):                   # order preservation vs the previous read
        if sigma[e][l2] is not None:
            return j - 1 >= sigma[e][l2]
    return True


def tight(inst: Instance, windows, sigma, thr, ce, boundary="vacuous", F=None, Th=None) -> bool:
    """Every legal one-step-staler move breaks some chain's requirement."""
    if F is None:
        F = compose_sources(inst, sigma, boundary)
    if Th is None:
        Th = requirements(inst, sigma, thr)
    for e, (p, c) in enumerate(inst.edges):
        for l in range(inst.n_jobs(c)):
            if not legal_decrement(windows, sigma, e, l):
                continue
            j = sigma[e][l]
            ok = False
            for ci, _q in ce.get(e, ()):
                R = Th[ci].get((c, l))
                if R is None:
                    continue
                if F[ci][(p, j - 1)] < R:             # decrement would push the source below R
                    ok = True
                    break
            if not ok:
                return False
    return True


# =============================================================================
# Phase 1: requirement propagation with carrier branching
# =============================================================================
def _edge_assignments(inst, windows, e, theta, lam, ce, boundary, H=None):
    """Yield (sigma_e, theta_updates) for edge e given the current requirement tables.
    theta_updates: {ci: {(p, j): R}} to be merged into theta (middle chains only).
    A read j above the pinned position is a candidate iff for SOME middle chain with
    requirement R at this consumer:
        theta_hat(p, j-1) < R            (jobs <= j-1 carry only smaller requirements)
        Lambda(p, j-1) < R <= H(p, j)    (j-1 can stay below R, j can reach R)
        strict_pair(p, j-1, j)           (j-1 and j can read different upstream jobs)
    and any read (pinned included) is dead unless R <= H(p, read) for every chain."""
    p, c = inst.edges[e]
    n_c = inst.n_jobs(c)
    chains = ce.get(e, ())
    # requirements of every consumer of this edge, split by source-chain / middle-chain
    req = []
    for l in range(n_c):
        src_req, mid_req = 0, []
        for ci, q in chains:
            R = theta[ci].get((c, l))
            if R is None:
                continue
            if q == 1:
                src_req = max(src_req, R)
            else:
                mid_req.append((ci, R))
        req.append((src_req, mid_req))

    def theta_hat(ci, upd, jmax):
        """max requirement of chain ci already placed on jobs <= jmax of p."""
        best = 0
        for (t, j), v in upd.get(ci, {}).items():
            if j <= jmax and v > best:
                best = v
        return best

    # iterative DFS over consumers
    sigma_e: List[Optional[int]] = [None] * n_c
    upd: Dict[int, Dict[Tuple[int, int], int]] = {}
    stack = [(0, None, None)]                          # (l, candidates iterator, undo record)
    # explicit recursion with generators
    def rec(l, last):
        if l == n_c:
            yield list(sigma_e), {ci: dict(d) for ci, d in upd.items()}
            return
        lo, hi = windows[e][l]
        if lo is None:                                 # reads nothing
            src_req, mid_req = req[l]
            if boundary == "unbounded" and (src_req or mid_req):
                return                                 # requirement cannot be met: branch dies
            sigma_e[l] = None
            yield from rec(l + 1, last)
            return
        src_req, mid_req = req[l]
        base = max(lo, last, src_req)
        if base > hi:
            return                                     # dead: requirement above the window
        cands = []
        if H is None or all(R <= H[ci].get((p, base), POS) for ci, R in mid_req):
            cands.append(base)
        for j in range(base + 1, hi + 1):
            if H is not None and any(R > H[ci].get((p, j), POS) for ci, R in mid_req):
                continue                               # some requirement unreachable from j
            for ci, R in mid_req:
                lam_v = lam[ci].get((p, j - 1), 0)
                if max(lam_v, theta_hat(ci, upd, j - 1)) >= R:
                    continue
                if H is not None and not strict_pair(inst, windows, ci, p, j - 1, j):
                    continue
                cands.append(j)
                break
        for j in cands:
            sigma_e[l] = j
            added = []
            for ci, R in mid_req:
                d = upd.setdefault(ci, {})
                old = d.get((p, j))
                if old is None or old < R:
                    d[(p, j)] = R
                    added.append((ci, old))
            yield from rec(l + 1, j)
            for ci, old in added:                      # undo
                if old is None:
                    del upd[ci][(p, j)]
                else:
                    upd[ci][(p, j)] = old
        sigma_e[l] = None

    yield from rec(0, 0)


def phase1(inst: Instance, windows, thr, lam, ce, boundary="vacuous", H=None):
    """Yield candidate gjlds (dict e -> list of reads)."""
    order = topo_order(inst)[::-1]                     # sinks first
    in_edges = defaultdict(list)
    for e, (p, c) in enumerate(inst.edges):
        in_edges[c].append(e)
    slots = [e for v in order for e in in_edges[v]]    # edges in processing order
    theta = [{(path[-1], m): v for m, v in thr[ci].items()} for ci, (path, _) in enumerate(inst.chains)]
    sigma: Dict[int, list] = {}

    def rec(k):
        if k == len(slots):
            yield dict(sigma)
            return
        e = slots[k]
        for sig_e, upd in _edge_assignments(inst, windows, e, theta, lam, ce, boundary, H):
            sigma[e] = sig_e
            saved = {}
            for ci, d in upd.items():
                saved[ci] = dict(theta[ci])
                for key, v in d.items():
                    if theta[ci].get(key, 0) < v:
                        theta[ci][key] = v
            yield from rec(k + 1)
            for ci, d in saved.items():
                theta[ci] = d
            del sigma[e]

    yield from rec(0)


def minimal_certified(inst: Instance, windows=None, boundary="vacuous", stats=None,
                      max_candidates=None, strong=True):
    """List of all minimal certified gjlds (each: list over edges of read lists).
    stats (dict, optional) receives 'candidates' (Phase-1 branches) and 'truncated'."""
    windows = windows if windows is not None else windows_of(inst)
    thr = thresholds(inst)
    lam = floors(inst, windows, boundary)
    H = ceilings(inst, windows, boundary) if strong else None
    ce = chains_through(inst)
    out, n_cand = [], 0
    if stats is not None:
        stats["truncated"] = False
    for cand in phase1(inst, windows, thr, lam, ce, boundary, H):
        n_cand += 1
        if max_candidates is not None and n_cand > max_candidates:
            if stats is not None:
                stats["truncated"] = True
            break
        sigma = [cand[e] for e in range(len(inst.edges))]
        F = compose_sources(inst, sigma, boundary)
        if not certified(inst, sigma, thr, boundary, F):
            continue
        if tight(inst, windows, sigma, thr, ce, boundary, F):
            out.append(sigma)
    if stats is not None:
        stats["candidates"] = n_cand
    return out


# =============================================================================
# Factorization: chains that share no data edge have independent antichains
# =============================================================================
def components(inst: Instance):
    """Union-find over chains: two chains are coupled iff they share a data edge
    (their requirements land on the same producer jobs and the shared edge's reads
    are order-coupled).  Returns [(chain ids, edge ids)] plus the edge ids used by
    no chain (their reads are pinned in every minimal element)."""
    emap = inst.edge_index()
    parent = list(range(len(inst.chains)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    edge_chains = defaultdict(list)
    for ci, (path, _L) in enumerate(inst.chains):
        for q in range(1, len(path)):
            edge_chains[emap[(path[q - 1], path[q])]].append(ci)
    for e, cis in edge_chains.items():
        for ci in cis[1:]:
            parent[find(ci)] = find(cis[0])
    groups = defaultdict(set)
    for ci in range(len(inst.chains)):
        groups[find(ci)].add(ci)
    comps = []
    for cis in groups.values():
        es = sorted({e for e, cs in edge_chains.items() if any(c in cis for c in cs)})
        comps.append((sorted(cis), es))
    comps.sort()
    unused = sorted(e for e in range(len(inst.edges)) if e not in edge_chains)
    return comps, unused


def minimal_certified_factored(inst: Instance, windows=None, boundary="vacuous", stats=None,
                               max_candidates=None):
    """Antichain in FACTORED form: [(chain ids, edge ids, list of partial gjlds over
    those edges)] per component, plus the pinned reads of the edges no chain uses.
    The full antichain is the product over components (exact: certification is a
    conjunction over chains and a one-step-staler move touches one edge only).
    Returns (factors, pinned_unused, total) with total = product of factor sizes."""
    from dataclasses import replace
    windows = windows if windows is not None else windows_of(inst)
    comps, unused = components(inst)
    factors, total = [], 1
    if stats is not None:
        stats["candidates"], stats["truncated"], stats["components"] = 0, False, len(comps)
    for cis, es in comps:
        sub = replace(inst, edges=tuple(inst.edges[e] for e in es),
                      queue=tuple(inst.queue[e] for e in es),
                      chains=tuple(inst.chains[ci] for ci in cis))
        st = {}
        mins = minimal_certified(sub, [windows[e] for e in es], boundary, st, max_candidates)
        if stats is not None:
            stats["candidates"] += st["candidates"]
            stats["truncated"] = stats["truncated"] or st["truncated"]
        factors.append((cis, es, mins))
        total *= len(mins)
    pinned = {}
    for e in unused:
        reads, last = [], 0
        for lo, hi in windows[e]:
            if lo is None:
                reads.append(None)
            else:
                last = max(lo, last)
                reads.append(last)
        pinned[e] = reads
    return factors, pinned, total


def expand_factored(inst: Instance, factors, pinned):
    """Materialize the product (small instances only) as full gjlds."""
    ne = len(inst.edges)
    for combo in itertools.product(*[f[2] for f in factors]):
        g = [None] * ne
        for (cis, es, _m), part in zip(factors, combo):
            for k, e in enumerate(es):
                g[e] = list(part[k])
        for e, reads in pinned.items():
            g[e] = list(reads)
        yield g


# =============================================================================
# Brute force (small instances only): enumerate every gjld
# =============================================================================
def edge_sequences(windows_e):
    """All order-preserving read sequences of one edge (None for empty windows)."""
    n = len(windows_e)
    seq: List[Optional[int]] = [None] * n

    def rec(l, last):
        if l == n:
            yield tuple(seq)
            return
        lo, hi = windows_e[l]
        if lo is None:
            seq[l] = None
            yield from rec(l + 1, last)
            return
        for j in range(max(lo, last), hi + 1):
            seq[l] = j
            yield from rec(l + 1, j)
    yield from rec(0, 0)


def raw_count(windows) -> int:
    n = 1
    for w in windows:
        n *= sum(1 for _ in edge_sequences(w))
    return n


def leq(g, h) -> bool:
    """g <= h in the freshness order (None reads are equal in both by construction)."""
    for rg, rh in zip(g, h):
        for a, b in zip(rg, rh):
            if a is None or b is None:
                continue
            if a > b:
                return False
    return True


def brute_force(inst: Instance, windows=None, boundary="vacuous", exact=True, cap=200_000):
    """Enumerate all gjlds: certified (threshold form), minimal certified (true
    minimality, pairwise), and -- if exact -- the exact-worst-age certificate via
    dacalc (T5, floor semantics) to measure how conservative the threshold form is."""
    windows = windows if windows is not None else windows_of(inst)
    raw = raw_count(windows)
    if raw > cap:
        raise ValueError(f"raw={raw} > cap")
    thr = thresholds(inst)
    seqs = [list(edge_sequences(w)) for w in windows]
    cert, cert_exact, dead = [], 0, 0
    if exact:
        from dacalc import DAGraph
    for combo in itertools.product(*seqs):
        sigma = [list(r) for r in combo]
        c = certified(inst, sigma, thr, boundary)
        ex = None
        if exact:
            g = DAGraph(inst, sigma, comm="buffered", net="ignore")
            mx, vals = g.worst_da()
            if vals is None:                          # no deadline-feasible realization at all
                dead += 1
                ex = c                                # vacuously certified: nothing to compare
            else:
                ex = all(v < inst.chains[g.da_edges[k][3]][1] for k, v in enumerate(vals))
                if boundary == "unbounded":
                    # a broken chain is uncertified under this convention
                    F = compose_sources(inst, sigma, boundary)
                    for ci, (path, _L) in enumerate(inst.chains):
                        for m in thr[ci]:
                            if F[ci][(path[-1], m)] == NEG:
                                ex = False
            cert_exact += bool(ex)
            if c and not ex:
                raise AssertionError("threshold certificate not sound vs exact")
        if c:
            cert.append(combo)
    if len(cert) <= 3000:
        # true minimality: pairwise comparison (independent of any lemma)
        minimal = [g for g in cert if not any(h != g and leq(h, g) for h in cert)]
    else:
        # large certified sets: lower-cover test (exact whenever CERT is an up-set,
        # Lemma A; the pairwise form was used on the first 268-instance battery)
        cert_set = set(cert)
        minimal = []
        for g in cert:
            sigma = [list(r) for r in g]
            has_cover = False
            for e in range(len(sigma)):
                for l in range(len(sigma[e])):
                    if legal_decrement(windows, sigma, e, l):
                        h = [list(r) for r in sigma]
                        h[e][l] -= 1
                        if tuple(map(tuple, h)) in cert_set:
                            has_cover = True
                            break
                if has_cover:
                    break
            if not has_cover:
                minimal.append(g)
    return dict(raw=raw, n_cert=len(cert), n_cert_exact=(cert_exact if exact else None),
                dead=(dead if exact else None), minimal=[[list(r) for r in g] for g in minimal])


# =============================================================================
if __name__ == "__main__":
    # the running example of ANTICHAIN.md: A=5, B=10, C=20, W=1, L=18
    inst = Instance((5, 10, 20), (1, 1, 1), ("cu0", "cu1", "cu2"), ("S1", "S1", "S1"),
                    ((0, 1), (1, 2)), ("q3", "q3"), {}, 5, 2, (((0, 1, 2), 18),))
    win = windows_of(inst)
    print("windows:", win)
    print("thresholds:", thresholds(inst))
    st = {}
    mins = minimal_certified(inst, win, stats=st)
    print("minimal certified (algorithm):", mins, "candidates:", st["candidates"])
    bf = brute_force(inst, win)
    print("brute force: raw", bf["raw"], "cert", bf["n_cert"], "cert_exact", bf["n_cert_exact"],
          "minimal", bf["minimal"])
    assert sorted(map(str, mins)) == sorted(map(str, bf["minimal"]))
    print("OK")
