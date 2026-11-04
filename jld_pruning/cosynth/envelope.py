"""envelope.py -- SET-LEVEL classification of edge JLDs without enumerating graph JLDs.

Question answered per edge JLD p of edge e: can p appear in (i) a realizable
graph JLD (deadline-feasible schedule exists), (ii) a latency-possible one
(D* < L), (iii) a latency-certified one (D^max < L)?  Everything is computed on
ONE constraint graph per p in which every OTHER edge is replaced by the
ENVELOPE of its whole edge-JLD set:

  lower-bound rows (precedence s_c >= avail(sigma)) : stalest allowed read
                                                      (earliest availability)
  upper-bound rows (register overwrite s_c <= f(P_{sigma+1}), local edges only)
                                                    : freshest allowed read
  age rows of every sink                            : freshest COMPOSED source
                                                      (through p at the freshest
                                                       reachable consumer of e)
Each row of any concrete completion is at least as tight as its envelope row, so
  envelope graph deadline-infeasible   => p is DEAD in every completion
  envelope D*  >= L                    => p is IMPOSSIBLE in every completion
and, as a membership WITNESS, D^max(p + freshest others) < L => p lies in a
certified graph JLD.  Cost: Sum_e |S_e| Bellman-Ford passes, no product.

Semantics (user, 09-16): one hyperperiod from t = 0 (no previous-HP reads),
compute starts free before the deadline, local edge = shared register with
overwrite, remote edge = JLD-designated flows through the fixed GCL (monotone
map, contention-free), no CU contention in this module.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

from collections import deque
from typing import Dict, List, Optional, Tuple

from cosynth import Instance
from gcl_net import arrival as _bc_arrival


class EnvGraph:
    """Constraint graph for a chain in which edge `fixed_e` carries the reads
    `fixed_reads` and every other edge carries its envelope (or, with
    mode="freshest", the freshest reads -- the certification witness)."""

    def __init__(self, inst: Instance, windows, fixed_e: int, fixed_reads, mode="envelope",
                 net="gcl"):
        self.inst = inst
        hp = inst.hp
        self.idx: Dict[tuple, int] = {("z",): 0}
        for t in range(len(inst.per)):
            for k in range(inst.n_jobs(t)):
                self.idx[(t, k)] = len(self.idx)
        self.n = len(self.idx)
        self.add: List[Tuple[int, int, int]] = []          # x_j >= x_i + w
        self.gcl: List[Tuple[int, int, int, tuple, str]] = []   # x_j >= Gamma(x_i + off)
        self.age: List[Tuple[int, int, int]] = []          # x_src >= x_snk + w - D
        for t in range(len(inst.per)):
            T, C = inst.per[t], inst.wc[t]
            for k in range(inst.n_jobs(t)):
                j = self.idx[(t, k)]
                self.add.append((0, j, k * T))
                self.add.append((j, 0, -((k + 1) * T - C)))
                if k:
                    self.add.append((self.idx[(t, k - 1)], j, C))
        # reads: per consumer job, the (lower-bound read, upper-bound read)
        self.lo_read, self.hi_read = [], []
        for e, (p, c) in enumerate(inst.edges):
            Cp = inst.wc[p]
            route = () if net == "ignore" else inst.route(e)
            np_ = inst.n_jobs(p)
            lo, hi = [], []
            for l in range(inst.n_jobs(c)):
                if e == fixed_e:
                    i_lo = i_hi = fixed_reads[l]
                else:
                    w0, w1 = windows[e][l]
                    if mode == "freshest":
                        i_lo = i_hi = w1
                    else:
                        i_lo, i_hi = w0, w1
                lo.append(i_lo)
                hi.append(i_hi)
                jc = self.idx[(c, l)]
                if i_lo is not None:                      # precedence, loosest = stalest
                    ip = self.idx[(p, i_lo)]
                    if route:
                        self.gcl.append((ip, jc, Cp, route, inst.queue[e]))
                    else:
                        self.add.append((ip, jc, Cp))
                if i_hi is not None and not route and i_hi + 1 < np_:   # register overwrite, loosest = freshest
                    self.add.append((jc, self.idx[(p, i_hi + 1)], -Cp))
            self.lo_read.append(lo)
            self.hi_read.append(hi)
        # ages: sink m -> freshest composed source (through hi reads)
        emap = inst.edge_index()
        for path, L in inst.chains:
            t_snk = path[-1]
            for m in range(inst.n_jobs(t_snk)):
                idx, ok = m, True
                for q in range(len(path) - 1, 0, -1):
                    e = emap[(path[q - 1], path[q])]
                    idx = self.hi_read[e][idx]
                    if idx is None:
                        ok = False
                        break
                if ok:
                    self.age.append((self.idx[(t_snk, m)], self.idx[(path[0], idx)], inst.wc[t_snk]))

    def longest(self, D: Optional[int], with_age=True):
        """Least solution (ASAP) or None if a positive cycle / deadline violation."""
        adj: Dict[int, list] = {}
        for i, j, w in self.add:
            adj.setdefault(i, []).append((j, w, None))
        if with_age:
            for i, j, w in self.age:
                adj.setdefault(i, []).append((j, w - D, None))
        for i, j, off, route, q in self.gcl:
            adj.setdefault(i, []).append((j, off, (route, q)))
        INF = float("-inf")
        dist = [INF] * self.n
        dist[0] = 0
        inq = [False] * self.n
        cnt = [0] * self.n
        dq = deque([0])
        inq[0] = True
        inst = self.inst
        while dq:
            i = dq.popleft()
            inq[i] = False
            for j, w, g in adj.get(i, ()):
                if g is None:
                    nd = dist[i] + w
                else:
                    nd = _bc_arrival(inst.ports, g[0], g[1], inst.TG, inst.OPEN, dist[i] + w)
                if nd > dist[j]:
                    if j == 0:
                        return None
                    dist[j] = nd
                    cnt[j] += 1
                    if cnt[j] > self.n + 1:
                        return None
                    if not inq[j]:
                        inq[j] = True
                        dq.append(j)
        return dist

    def dead(self) -> bool:
        return self.longest(None, with_age=False) is None

    def dastar(self):
        hp = self.inst.hp
        hi = 4 * hp + 4
        if self.longest(hi) is None:
            return None
        lo = 0
        while lo < hi:
            mid = (lo + hi) // 2
            if self.longest(mid) is not None:
                hi = mid
            else:
                lo = mid + 1
        return lo

    def dmax(self):
        """max over sinks of (latest finish of sink - earliest start of source) in the
        graph WITHOUT age rows (= T5, exact worst case for the witness graph)."""
        es = self.longest(None, with_age=False)
        if es is None:
            return None
        # latest starts: longest paths on the reversed graph (additive rows only; GCL
        # rows are lower bounds on consumers and do not bound producers from above)
        adj: Dict[int, list] = {}
        for i, j, w in self.add:
            adj.setdefault(j, []).append((i, w))
        INF = float("-inf")
        y = [INF] * self.n
        y[0] = 0
        inq = [False] * self.n
        cnt = [0] * self.n
        dq = deque([0])
        while dq:
            i = dq.popleft()
            inq[i] = False
            for j, w in adj.get(i, ()):
                if y[i] + w > y[j]:
                    if j == 0:
                        return None
                    y[j] = y[i] + w
                    cnt[j] += 1
                    if cnt[j] > self.n + 1:
                        return None
                    if not inq[j]:
                        inq[j] = True
                        dq.append(j)
        ls = [-v for v in y]
        worst = None
        for snk, src, C in self.age:
            v = ls[snk] + C - es[src]
            worst = v if worst is None else max(worst, v)
        return worst


def windows_of(inst: Instance):
    """Per edge, per consumer: (oldest, latest) readable producer (one-shot, clamp 0);
    (None, None) if empty."""
    out = []
    for e in range(len(inst.edges)):
        de = inst.data_edge(e)
        row = []
        for l in range(de.m_c):
            lo, hi = de.p_oldest(l), de.p_latest(l)
            row.append((lo, hi) if lo <= hi else (None, None))
        out.append(row)
    return out


def classify_edge(inst: Instance, windows, e: int, ejlds, L: float, net="gcl"):
    """-> list of (dead_env, impossible_env, certified_witness) per ejld of edge e."""
    out = []
    for reads in ejlds:
        g = EnvGraph(inst, windows, e, reads, mode="envelope", net=net)
        dead = g.dead()
        imp = True
        if not dead:
            d = g.dastar()
            imp = d is None or d >= L
        cert = False
        if not dead:
            gw = EnvGraph(inst, windows, e, reads, mode="freshest", net=net)
            if not gw.dead():
                dm = gw.dmax()
                cert = dm is not None and dm < L
        out.append((dead, imp, cert))
    return out
