"""dacalc.py -- an EXACT data-age calculus for job-level dependencies.

Setting: a graph JLD g (one producer job per consumer job), implicit deadlines,
periodic steady state, non-preemptive jobs of length C, and -- in this module --
NO resource contention (every job on its own unit; the network, if present, as
a monotone delay map).  Everything is integer time.

Theorem 1 (difference-constraint form).  For a bound D the realizations of g
with max data age <= D are exactly the integer solutions of a system of
difference constraints
      x_j - x_i >= w_ij
over the job start times (plus a zero node for releases / deadlines):
   release      s >= r                      deadline    s <= d - C
   task order   s[t][k+1] >= s[t][k] + C
   read (A6)    s[c][l] >= s[p][sigma] + C_p            (local edge)
   implicit     s[c][l] <= s[p][sigma+1] + C_p          (optional)
   data age     s[src(m)] >= s[snk][m] + C_snk - D      (per sink job m)
Periodic copies (index < 0) are substituted by s[k+n] - hp.  Such a system is
feasible iff its constraint graph has no positive cycle (longest-path form),
and its solution set is a lattice whose least element is the ASAP realization
and whose greatest element is the ALAP realization.

Theorem 2 (max cycle ratio).  Let every data-age constraint carry weight
(C_snk - D) i.e. a fixed part C_snk and one unit of "D-count".  A cycle c with
fixed weight w(c) and k(c) >= 1 data-age edges is positive iff D < w(c)/k(c).
Hence the smallest realizable max data age of g is
      D*(g) = max over cycles c with k(c) >= 1 of  ceil( w(c) / k(c) )
(integer grid; = the maximum cycle ratio of the constraint graph).  Cycles with
k = 1 close a single sink chain through releases / deadlines / reads -- that is
the world of every compositional (per-edge, per-pair) bound.  Cycles with
k >= 2 chain SEVERAL sinks through shared junction jobs and same-task order;
no sum-of-segment bound can see them.

Theorem 3 (induced dominance).  For a fixed realization S the "latest
available" reads are realizable by S and give a pointwise-minimal data age
among all graph JLDs realizable by S.  So min over (g, S) = min over S, and
only induced graph JLDs matter.

Theorem 4 (monotonicity / exact partial evaluation).  D* is monotone
non-decreasing in the constraint set.  For a PARTIAL assignment (some edges
fixed, the others absent) the max cycle ratio of the partial graph is an
admissible lower bound on every completion, exact on that relaxation; taking
windows of w consecutive edges gives a hierarchy that starts at the per-edge
level (w = 1) and is exact at w = #edges.

This module: build_graph, feasible(D) by Bellman-Ford (longest paths),
dastar(g) by binary search on D with the critical cycle (and its k) extracted
at D* - 1, and a Kleene-iteration variant that admits the fixed-GCL delay map.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

from collections import deque
from typing import Dict, List, Optional, Tuple

from cosynth import Instance, KBACK, TAU
from gcl_net import arrival as _bc_arrival

ZERO = ("zero",)


class DAGraph:
    """Constraint graph of (instance, gjld). Nodes: ("zero",) and (t, k) for the
    jobs of one hyperperiod. Edge i -> j with weight w means x_j >= x_i + w.
    Data-age edges are stored separately (fixed part; the -D is added at query
    time). Remote edges: either additive with a fixed best-case delay (delay
    mode "const"), or a monotone GCL map applied in Kleene iteration ("gcl")."""

    def __init__(self, inst: Instance, sigma, comm="buffered", da="sink", net="const"):
        assert da == "sink", "only the sink semantics is implemented here"
        self.inst, self.sigma, self.comm, self.net = inst, sigma, comm, net
        hp = inst.hp
        self.nodes: List[tuple] = [ZERO]
        self.idx: Dict[tuple, int] = {ZERO: 0}
        for t in range(len(inst.per)):
            for k in range(inst.n_jobs(t)):
                self.idx[(t, k)] = len(self.nodes)
                self.nodes.append((t, k))
        self.fixed: List[Tuple[int, int, int]] = []       # (i, j, w): x_j >= x_i + w
        self.da_edges: List[Tuple[int, int, int, int]] = []   # (i, j, w_fixed, chain, ) : x_j >= x_i + w - D
        self.gcl_edges: List[Tuple[int, int, int, int, tuple, str]] = []  # (i, j, ready_off, wait_off, route, q)

        def job(t, k):
            """(node index, time offset) of job k of task t with periodic copies."""
            n = inst.n_jobs(t)
            w = k // n
            return self.idx[(t, k - w * n)], w * hp

        for t in range(len(inst.per)):
            T, C = inst.per[t], inst.wc[t]
            for k in range(inst.n_jobs(t)):
                j = self.idx[(t, k)]
                self.fixed.append((0, j, k * T))                  # s >= r
                self.fixed.append((j, 0, -((k + 1) * T - C)))     # s <= d - C
                if k:
                    self.fixed.append((self.idx[(t, k - 1)], j, C))
        for e, (p, c) in enumerate(inst.edges):
            if sigma[e] is None:                                  # unassigned edge (partial graph)
                continue
            Cp = inst.wc[p]
            route = inst.route(e)
            np_ = inst.n_jobs(p)
            for l, i in enumerate(sigma[e]):
                if i is None:                                     # reads nothing
                    continue
                jc = self.idx[(c, l)]
                ip, off = job(p, i)
                if not route or net == "ignore":
                    self.fixed.append((ip, jc, off + Cp))
                elif net == "const":
                    # best-case GCL traversal from the producer's RELEASE + C (sound lower delay)
                    rel = i * inst.per[p] + Cp
                    delay = _bc_arrival(inst.ports, route, inst.queue[e], inst.TG, inst.OPEN, rel) - rel
                    self.fixed.append((ip, jc, off + Cp + delay))
                else:                                             # exact monotone map
                    self.gcl_edges.append((ip, jc, off + Cp, 0, route, inst.queue[e]))
                if comm == "implicit" and i + 1 < np_:
                    ip2, off2 = job(p, i + 1)
                    if not route or net == "ignore":
                        self.fixed.append((jc, ip2, -(off2 + Cp)))   # s_c <= s_p' + Cp
                    # (remote implicit overwrite omitted: arrival-based, not additive)
        emap = inst.edge_index()
        for ci, (path, L) in enumerate(inst.chains):
            t_snk = path[-1]
            for m in range(inst.n_jobs(t_snk)):
                idx, tcur = m, t_snk
                broken = False
                for q in range(len(path) - 1, 0, -1):
                    e = emap[(path[q - 1], path[q])]
                    if sigma[e] is None:                          # suffix ends here: sub-chain DA
                        break
                    tc = path[q]
                    mc = inst.n_jobs(tc)
                    w = idx // mc
                    v = sigma[e][idx - w * mc]
                    if v is None:                                 # chain hits "reads nothing"
                        broken = True
                        break
                    idx = v + w * inst.n_jobs(path[q - 1])
                    tcur = path[q - 1]
                if broken:
                    continue
                isrc, off = job(tcur, idx)
                # s_src + off >= s_snk + C - D  ->  x_src >= x_snk + (C - off) - D
                self.da_edges.append((self.idx[(t_snk, m)], isrc, inst.wc[t_snk] - off, ci))
        self.n = len(self.nodes)

    # --------------------------------------------------------------------------
    def longest_paths(self, D: Optional[int], Ls: Optional[list] = None):
        """Bellman-Ford / Kleene iteration in longest-path form from the zero node.
        D: uniform data-age bound; Ls: per-chain bounds (overrides D).
        Returns (dist, None) if consistent (dist = ASAP realization), else
        (None, cycle) where cycle is a list of node indices on a positive cycle."""
        INF = float("-inf")
        n = self.n
        dist = [INF] * n
        dist[0] = 0
        pred = [-1] * n
        edges = list(self.fixed)
        for (i, j, w, ci) in self.da_edges:
            bound = Ls[ci] if Ls is not None else D
            edges.append((i, j, w - bound))
        adj: Dict[int, list] = {}
        for (a, b, w) in edges:
            adj.setdefault(a, []).append((b, w))
        inq = [False] * n
        q = deque([0])
        inq[0] = True
        count = [0] * n
        ub = [None] * n                                   # for GCL map: none
        while q:
            i = q.popleft()
            inq[i] = False
            di = dist[i]
            relax = []
            for (b, w) in adj.get(i, ()):
                relax.append((b, di + w))
            for (b, ready, _z, route, qn) in self._gadj().get(i, ()):
                t = di + ready
                arr = _bc_arrival(self.inst.ports, route, qn, self.inst.TG, self.inst.OPEN, t)
                relax.append((b, arr))
            for b, nd in relax:
                if nd > dist[b]:
                    if b == 0:                            # x_zero must stay 0 (GCL windows are
                        pred[b] = i                       # absolute): a raise = positive cycle
                        return None, self._trace(pred, b)
                    dist[b] = nd
                    pred[b] = i
                    count[b] += 1
                    if count[b] > n + 1:                  # positive cycle
                        return None, self._trace(pred, b)
                    if not inq[b]:
                        inq[b] = True
                        q.append(b)
        return dist, None

    def _adj(self, edges):
        key = id(edges)
        if getattr(self, "_adj_key", None) != key:
            adj: Dict[int, list] = {}
            for (a, b, w) in edges:
                adj.setdefault(a, []).append((b, w))
            self._adj_cache, self._adj_key = adj, key
        return self._adj_cache

    def _gadj(self):
        if not hasattr(self, "_gadj_cache"):
            g: Dict[int, list] = {}
            for (a, b, ready, z, route, qn) in self.gcl_edges:
                g.setdefault(a, []).append((b, ready, z, route, qn))
            self._gadj_cache = g
        return self._gadj_cache

    def _trace(self, pred, b):
        seen, x = {}, b
        for _ in range(self.n + 2):
            x = pred[x]
        cyc, start = [x], pred[x]
        while start != x:
            cyc.append(start)
            start = pred[start]
        return cyc[::-1]

    # --------------------------------------------------------------------------
    def feasible(self, D=None, Ls=None) -> bool:
        return self.longest_paths(D, Ls)[0] is not None

    def dastar(self, hi=None):
        """(D*, critical cycle info) -- smallest D with a realization; None if
        none exists even for D = hi (deadline-infeasible)."""
        hp = self.inst.hp
        hi = hi if hi is not None else 4 * hp + 4
        if not self.feasible(hi):
            return None, None
        lo = 0
        while lo < hi:                                    # smallest feasible D
            mid = (lo + hi) // 2
            if self.feasible(mid):
                hi = mid
            else:
                lo = mid + 1
        info = None
        if lo > 0:
            _, cyc = self.longest_paths(lo - 1)
            info = self.cycle_info(cyc, lo - 1) if cyc else None
        return lo, info

    def worst_da(self):
        """Theorem 5: the LARGEST data age any deadline-feasible realization of g
        can exhibit, per sink job = C_snk - off - longest_path(snk -> src) in the
        constraint graph WITHOUT the (A) rows (additive rows only; a GCL map is
        replaced by its best-case constant, which keeps the value an upper
        bound). Returns (max over sinks, [per-sink values]); None if the graph
        has a positive cycle (no realization at all)."""
        edges = list(self.fixed)
        for (i, j, ready, _z, route, qn) in self.gcl_edges:
            rel = ready
            edges.append((i, j, ready))                      # conservative: zero network delay
        adj: Dict[int, list] = {}
        for (a, b, w) in edges:
            adj.setdefault(a, []).append((b, w))
        n = self.n
        cache = {}

        def longest_from(src):
            if src in cache:
                return cache[src]
            INF = float("-inf")
            dist = [INF] * n
            dist[src] = 0
            q, inq, cnt = deque([src]), [False] * n, [0] * n
            inq[src] = True
            while q:
                i = q.popleft()
                inq[i] = False
                for (b, w) in adj.get(i, ()):
                    nd = dist[i] + w
                    if nd > dist[b]:
                        dist[b] = nd
                        cnt[b] += 1
                        if cnt[b] > n + 1:
                            return None
                        if not inq[b]:
                            inq[b] = True
                            q.append(b)
            cache[src] = dist
            return dist

        vals = []
        for (snk, src, wfix, ci) in self.da_edges:
            dist = longest_from(snk)
            if dist is None:
                return None, None
            # DA = x_snk + C - (x_src + off) = wfix - (x_src - x_snk); max => min(x_src - x_snk)
            # min(x_src - x_snk) = -max(x_snk - x_src) = longest path snk -> src
            vals.append(wfix - dist[src] if dist[src] != float("-inf") else float("inf"))
        return (max(vals) if vals else None), vals

    def cycle_info(self, cyc, D):
        """(#data-age edges, #distinct sinks, fixed weight) of a cycle found at D."""
        da_set = {(i, j): w for (i, j, w, _) in self.da_edges}
        fx = {}
        for (i, j, w) in self.fixed:
            fx[(i, j)] = max(fx.get((i, j), float("-inf")), w)
        k, wsum, sinks = 0, 0, set()
        for a, b in zip(cyc, cyc[1:] + cyc[:1]):
            cand = []
            if (a, b) in fx:
                cand.append((fx[(a, b)], 0))
            if (a, b) in da_set:
                cand.append((da_set[(a, b)] - D, 1))
            if not cand:
                return None                               # (gcl edge) - not additive
            w, isda = max(cand)
            wsum += w + (D if isda else 0)
            if isda:
                k += 1
                sinks.add(a)
        return dict(k=k, sinks=len(sinks), w=wsum, length=len(cyc))


def induced_reads(inst: Instance, starts, net="ignore"):
    """Latest-available reads for a realization (starts[t][k]); previous-HP
    producers allowed (index < 0)."""
    sig = []
    for e, (p, c) in enumerate(inst.edges):
        Cp = inst.wc[p]
        np_ = inst.n_jobs(p)
        row = []
        for l in range(inst.n_jobs(c)):
            s = starts[c][l]
            best = None
            for i in range(np_ - 1, -KBACK - 1, -1):
                w = i // np_
                a = starts[p][i - w * np_] + w * inst.hp + Cp
                if a <= s:
                    best = i
                    break
            row.append(best if best is not None else -KBACK)
        sig.append(row)
    return sig


if __name__ == "__main__":
    import random
    from itertools import product
    from cosynth import Model, Options, draw_chain_instance, verify
    from ejld_core import build_ejld_set
    from dataclasses import replace
    rng = random.Random(21)
    mism, total, kk = 0, 0, {}
    for per in [(10, 20, 30), (30, 20, 10), (20, 10, 30, 30), (30, 20, 10, 20), (30, 10, 10, 30)]:
        inst = draw_chain_instance(per, rng)
        nc = replace(inst, cu=tuple(f"own{t}" for t in range(len(per))))
        sets = [[p.reads for p in build_ejld_set(inst.data_edge(e))] for e in range(len(per) - 1)]
        for combo in product(*sets):
            sigma = [list(r) for r in combo]
            g = DAGraph(nc, sigma, net="ignore")
            d1, info = g.dastar()
            o = Options(comm="buffered", wrap_reads=False, ignore_net=True, da_bounds=False,
                        objective="min_maxda")
            name, dt, sol = Model(nc, o, sigma_fixed=sigma).solve(time_limit=30, workers=2)
            d2 = sol.objective if sol else None
            total += 1
            if d1 != d2:
                mism += 1
                print("MISMATCH", per, sigma, d1, d2)
            if info:
                kk[info["k"]] = kk.get(info["k"], 0) + 1
    print(f"exactness check: {total} gjlds, {mism} mismatches; critical-cycle k histogram {kk}")
