"""cosynth.py -- EXACT co-synthesis of a graph JLD + time-triggered schedule
(compute + fixed-GCL TSN) under data-age bounds, with CP-SAT.

Fresh-eyes formulation (09-15). The JLD is NOT enumerated: for every consumer
job the producer it reads is ONE integer decision variable whose domain is the
analytic per-consumer window; everything else (job start times, frame slots,
the backward job chains of every sink job, the data ages) is derived from
those variables inside the model by element/precedence constraints. The
product space that the counting experiments fight (1e12..1e99 gjlds) is never
materialised -- the solver branches on |consumer jobs| integer variables and
propagates.

Model (integer time grid, C = WCET, implicit deadlines, phase 0, one HP,
PERIODIC steady state):

  jobs       s[t][k] in [k T_t, (k+1) T_t - C_t];  interval [s, s+C_t)
             NoOverlap per computing unit (non-preemptive), same-task order.
             Job k < 0 of a task is the periodic copy of job k+n from the
             previous hyperperiod: start s[k+n] - hp (assumption A5).
  reads      sigma[e][l] in window_e(l) (order-preserving). With
             wrap_reads=True the window may reach into the previous HP
             (indices -1, -2, ..): the consumer near t = 0 reads the value
             that is physically there in steady state. wrap_reads=False is
             the counting framework's one-shot model (no history, clamp 0).
  frames     remote edge, producer job k: one unit frame walking the manual
             route; hop start = o_link + q_off + n TG + ofs (ofs < OPEN, i.e.
             inside the fixed GCL window of its queue), hops chained
             store-and-forward, NoOverlap of frames per directed link taken
             MODULO hp (periodic link occupancy). send="all": every producer
             job transmits (physical implicit communication); send="read":
             only producers read by some consumer transmit (optional frames).
             avail[e][k] = arrival (remote) or finish (local).
  precedence s[c][l] >= avail[e][sigma[e][l]]                      (element)
  comm       implicit: s[c][l] <= avail[e][sigma[e][l] + 1]        (the value
             is not yet overwritten when the consumer starts; tie keeps the
             old value = ejld_core FRESHNESS_POLICY "loose"); buffered: none.
  data age   per chain and sink job m: walk the backward chain through the
             sigma variables (nested elements, periodic copies included),
             source start src;  DA = f(sink_m) - src ("sink") or
             f(sink_{m+1}) - src ("next", periodic wrap);  DA <= L - 1
             (strict DA < L on the integer grid).

verify() re-checks a returned solution independently of the solver.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))     # jld_pruning/

import random
import time
from dataclasses import dataclass, field
from functools import reduce
from math import gcd
from typing import Dict, List, Optional

from ortools.sat.python import cp_model

from ejld_core import DataEdge
from gcl_net import ECUS, LINKS, QUEUES, ROUTES, arrival as _bc_arrival

TAU = 1
KBACK = 3            # how many producer jobs of the previous HP a consumer may reach


def lcm(xs):
    return reduce(lambda a, b: a * b // gcd(a, b), xs)


def p_oldest_unclamped(de: DataEdge, l: int, policy: str = "loose") -> int:
    """ejld_core's freshness floor WITHOUT the clamp at 0 (negative = previous HP)."""
    if not de.local or policy == "off":
        return -10 ** 9
    num = l * de.Tc - 2 * de.Tp
    return (num // de.Tp + 1) if policy == "strict" else -((-num) // de.Tp)


# ---------------------------------------------------------------------------------
# instance
# ---------------------------------------------------------------------------------

@dataclass
class Instance:
    per: tuple                    # period per task
    wc: tuple                     # WCET per task
    cu: tuple                     # computing-unit id per task (same id => contend)
    ecu: tuple                    # ECU name per task (routes)
    edges: tuple                  # data edges (producer task, consumer task)
    queue: tuple                  # queue name per edge
    ports: dict                   # directed link -> GCL offset o
    TG: int
    OPEN: int
    chains: tuple                 # ((task path), L) ...
    q_off: dict = field(default_factory=lambda: {"q3": 0, "q4": 2})

    @property
    def hp(self):
        return lcm(sorted(set(self.per)))

    def n_jobs(self, t):
        return self.hp // self.per[t]

    def remote(self, e):
        p, c = self.edges[e]
        return self.ecu[p] != self.ecu[c]

    def route(self, e):
        p, c = self.edges[e]
        return ROUTES[(self.ecu[p], self.ecu[c])] if self.remote(e) else ()

    def data_edge(self, e):
        p, c = self.edges[e]
        return DataEdge(self.per[p], self.per[c], self.hp, self.wc[p], self.wc[c],
                        local=not self.remote(e))

    def n_remote(self):
        return sum(1 for e in range(len(self.edges)) if self.remote(e))

    def max_util(self):
        u = {}
        for t in range(len(self.per)):
            u[self.cu[t]] = u.get(self.cu[t], 0) + self.wc[t] / self.per[t]
        return max(u.values())

    def edge_index(self):
        return {pc: e for e, pc in enumerate(self.edges)}


def draw_chain_instance(per, rng, wc=None, TG=5, OPEN=2, alpha=1.0, L_mode="distinct",
                        cus_per_ecu=1, placement="random"):
    """Random chain instance on gcl_net's topology: random ECU placement, random
    queue per edge, random GCL offsets. L = alpha * sum(DISTINCT periods) (WATERS
    convention, user decision 09-15) or alpha * sum(periods) ("sum")."""
    n = len(per)
    wc = tuple(wc) if wc is not None else tuple(1 for _ in per)
    if placement == "random":
        ecu = tuple(rng.choice(ECUS) for _ in range(n))
    elif placement == "alternate2":                     # all 2-hop
        ecu = tuple(("S1", "S2")[k % 2] for k in range(n))
    elif placement == "alternate4":                     # all 4-hop
        ecu = tuple(("S1", "RS")[k % 2] for k in range(n))
    else:
        raise ValueError(placement)
    cu = tuple(f"{ecu[k]}/cu{rng.randrange(cus_per_ecu)}" for k in range(n))
    edges = tuple((k, k + 1) for k in range(n - 1))
    queue = tuple(rng.choice(QUEUES) for _ in edges)
    ports = {l: rng.randrange(TG) for l in LINKS}
    base = sum(set(per)) if L_mode == "distinct" else sum(per)
    L = int(round(alpha * base))
    return Instance(tuple(per), wc, cu, ecu, edges, queue, ports, TG, OPEN,
                    ((tuple(range(n)), L),))


# ---------------------------------------------------------------------------------
# model
# ---------------------------------------------------------------------------------

@dataclass
class Options:
    comm: str = "implicit"        # LOCAL edges: "implicit" (register: not-yet-overwritten) | "buffered"
                                  # REMOTE edges are always JLD-designated flows (one frame per read
                                  # producer job, shared by its readers, no overwrite constraint)
    da: str = "sink"              # "sink" | "next"
    send: str = None              # "read" (default: only designated producers transmit) | "all"
    domain: str = "analytic"      # "analytic" (freshness floor on local edges) | "timing"
    wrap_reads: bool = False      # True = periodic steady state (reads may reach previous HP);
                                  # False (default, user ruling) = one HP, no history: a consumer
                                  # with an empty window reads the initial value (no chain, no age)
    order_preserving: bool = True
    da_bounds: bool = True        # enforce the chain DA bounds at all
    gcl_solo_prune: bool = False  # pre-remove producers whose best-case arrival is late
    objective: str = "none"       # "none" | "min_maxda" | "min_slack"
    ignore_net: bool = False      # treat every edge as instantaneous (compute-only ladder)
    net_contention: bool = True   # False = frames must fit GCL windows but may overlap (relaxation)
    da_encoding: str = "propagate"  # "propagate" (source-start propagation) | "index" (nested index elements)
    capacity_cuts: bool = True    # per-(link, queue) frame-count <= GCL slots per HP (redundant, sound)

    def __post_init__(self):
        if self.send is None:
            self.send = "read"        # flows exist only for JLD-designated producer jobs


class Model:
    def __init__(self, inst: Instance, opts: Options = None,
                 sigma_fixed: Optional[List[List[int]]] = None):
        opts = opts or Options()
        self.inst, self.opts = inst, opts
        m = self.m = cp_model.CpModel()
        hp = inst.hp
        assert hp % inst.TG == 0, "GCL period must divide the hyperperiod"
        BIG = self.BIG = 4 * hp + 1000
        nT = len(inst.per)
        depth = max((len(p) - 1 for p, _ in inst.chains), default=1)

        # ---- jobs --------------------------------------------------------------
        self.s = []
        by_cu: Dict[str, list] = {}
        for t in range(nT):
            T, C = inst.per[t], inst.wc[t]
            row = []
            for k in range(inst.n_jobs(t)):
                s = m.NewIntVar(k * T, (k + 1) * T - C, f"s{t}_{k}")
                iv = m.NewIntervalVar(s, C, s + C, f"j{t}_{k}")
                by_cu.setdefault(inst.cu[t], []).append(iv)
                row.append(s)
            for k in range(len(row) - 1):
                m.Add(row[k + 1] >= row[k] + C)
            self.s.append(row)
        for ivs in by_cu.values():
            if len(ivs) > 1:
                m.AddNoOverlap(ivs)

        def s_ext(t, i):
            """Start expression of job i of task t, periodic copies for i outside."""
            n = inst.n_jobs(t)
            w = i // n                                     # HPs shifted (floor: <0 => previous)
            return self.s[t][i - w * n] + w * hp

        # ---- edges: sigma, frames, avail, precedence ------------------------------
        self.sigma, self.avail, self.hops, self.pres, self.K = [], [], [], [], []
        self.sigma_doms = []
        self.infeasible = False
        self.infeasible_reason = "empty read window"
        link_ivs: Dict[tuple, list] = {}
        for e, (p, c) in enumerate(inst.edges):
            np_, mc = inst.n_jobs(p), inst.n_jobs(c)
            Cp, Cc = inst.wc[p], inst.wc[c]
            de = inst.data_edge(e)
            route = () if opts.ignore_net else inst.route(e)
            K = min(KBACK, np_) if opts.wrap_reads else 0
            # domains
            doms = []
            for l in range(mc):
                lat = de.p_latest(l)
                old = p_oldest_unclamped(de, l) if opts.domain == "analytic" else -10 ** 9
                cand = list(range(max(-K, old), lat + 1))
                if opts.gcl_solo_prune and route:
                    cand = [i for i in cand
                            if _bc_arrival(inst.ports, route, inst.queue[e], inst.TG,
                                           inst.OPEN, i * inst.per[p] + Cp)
                            <= (l + 1) * inst.per[c] - Cc]
                if sigma_fixed is not None:
                    fx = sigma_fixed[e][l]
                    cand = [i for i in cand if i == fx]
                doms.append(cand)
            sig = []
            for l in range(mc):
                if not doms[l]:
                    sig.append(None)                           # reads nothing (initial value)
                else:
                    sig.append(m.NewIntVarFromDomain(cp_model.Domain.FromValues(doms[l]),
                                                     f"sig{e}_{l}"))
            if opts.order_preserving:
                prev = None
                for l in range(mc):
                    if sig[l] is None:
                        continue
                    if prev is not None:
                        m.Add(sig[l] >= prev)
                    prev = sig[l]
            # frames / avail (this HP's producers 0..np-1)
            hops_e, pres_e, avail_e = {}, {}, []
            for k in range(np_):
                fin = self.s[p][k] + Cp
                if not route:
                    avail_e.append(fin)
                    continue
                if opts.send == "all":
                    pres = None
                else:
                    lits = []
                    for l in range(mc):
                        if sig[l] is None:
                            continue
                        for kk in (k, k - np_):                 # read directly / by next-HP copy
                            if kk not in doms[l]:
                                continue
                            b = m.NewBoolVar(f"r{e}_{l}_{kk}")
                            m.Add(sig[l] == kk).OnlyEnforceIf(b)
                            m.Add(sig[l] != kk).OnlyEnforceIf(b.Not())
                            lits.append(b)
                    if not lits:
                        avail_e.append(BIG)                    # never read
                        continue
                    pres = m.NewBoolVar(f"pres{e}_{k}")
                    m.AddBoolOr(lits).OnlyEnforceIf(pres)
                    for b in lits:
                        m.AddImplication(b, pres)
                hs = []
                t_prev = fin
                for hidx, link in enumerate(route):
                    base = inst.ports[link] + inst.q_off[inst.queue[e]]
                    nvar = m.NewIntVar(-1, 2 * hp // inst.TG + 2, f"n{e}_{k}_{hidx}")
                    ofs = m.NewIntVar(0, inst.OPEN - TAU, f"o{e}_{k}_{hidx}")
                    h = m.NewIntVar(0, 2 * hp + 2 * inst.TG, f"h{e}_{k}_{hidx}")
                    m.Add(h == base + inst.TG * nvar + ofs)
                    hm = m.NewIntVar(0, hp - 1, f"hm{e}_{k}_{hidx}")
                    m.AddModuloEquality(hm, h, hp)
                    if pres is None:
                        m.Add(h >= t_prev)
                        iv = m.NewIntervalVar(hm, TAU, hm + TAU, f"f{e}_{k}_{hidx}")
                    else:
                        m.Add(h >= t_prev).OnlyEnforceIf(pres)
                        iv = m.NewOptionalIntervalVar(hm, TAU, hm + TAU, pres,
                                                      f"f{e}_{k}_{hidx}")
                    link_ivs.setdefault(link, []).append(iv)
                    hs.append(h)
                    t_prev = h + TAU
                hops_e[k], pres_e[k] = hs, pres
                avail_e.append(hs[-1] + TAU)
            # extended avail over producer indices [-K, np]  (index + K)
            def av_ext(i):
                if i < 0:
                    return avail_e[i + np_] - hp
                if i >= np_:
                    return avail_e[i - np_] + hp
                return avail_e[i]
            av_list = [av_ext(i) for i in range(-K, np_ + 1)]
            for l in range(mc):
                if sig[l] is None:
                    continue
                av = m.NewIntVar(-BIG, BIG, f"av{e}_{l}")
                m.AddElement(sig[l] + K, av_list, av)
                m.Add(self.s[c][l] >= av)
                if opts.comm == "implicit" and not route:      # register overwrite: LOCAL only
                    nx = m.NewIntVar(-BIG, BIG, f"nx{e}_{l}")
                    m.AddElement(sig[l] + K + 1, av_list, nx)
                    m.Add(self.s[c][l] <= nx)
            self.sigma.append(sig)
            self.sigma_doms.append([set(d) for d in doms])
            self.avail.append(avail_e)
            self.hops.append(hops_e)
            self.pres.append(pres_e)
            self.K.append(K)
        if opts.net_contention:
            for ivs in link_ivs.values():
                if len(ivs) > 1:
                    m.AddNoOverlap(ivs)
        if opts.capacity_cuts and opts.net_contention and not opts.ignore_net:
            # per (link, queue): #frames per HP <= #slots per HP. With send="all" the
            # count is a constant (pure precheck); with send="read" it is a
            # cardinality constraint over the presence literals.
            cap = hp // inst.TG * (inst.OPEN - TAU + 1)
            load: Dict[tuple, list] = {}
            for e, (p, c) in enumerate(inst.edges):
                route = () if opts.ignore_net else inst.route(e)
                for link in route:
                    for k in range(inst.n_jobs(p)):
                        if k not in self.hops[e]:
                            continue
                        load.setdefault((link, inst.queue[e]), []).append(self.pres[e][k])
            for key, lits in load.items():
                fixed = sum(1 for x in lits if x is None)
                if fixed > cap:
                    self.infeasible = True
                    self.infeasible_reason = f"link {key}: {fixed} frames > {cap} slots"
                opt = [x for x in lits if x is not None]
                if opt and fixed + len(opt) > cap:
                    m.Add(sum(opt) <= cap - fixed)

        VIRT = 10 ** 6                                          # "reads nothing" marker

        def sig_ext(e, l):
            """Read of consumer job l (periodic copy if l outside [0, mc)); VIRT if none."""
            p, c = inst.edges[e]
            np_, mc = inst.n_jobs(p), inst.n_jobs(c)
            w = l // mc
            v = self.sigma[e][l - w * mc]
            return VIRT if v is None else v + w * np_

        # ---- data-age bounds -----------------------------------------------------
        self.da_terms = []          # (chain idx, sink m, expr DA)
        emap = inst.edge_index()
        if opts.da_encoding == "propagate":
            self._da_propagate(emap)
        for ci, (path, L) in enumerate(inst.chains):
            if opts.da_encoding == "propagate":
                break
            if any(v is None for sg in self.sigma for v in sg):
                raise NotImplementedError("index encoding does not support empty read windows; "
                                          "use da_encoding='propagate'")
            t_src, t_snk = path[0], path[-1]
            n_snk = inst.n_jobs(t_snk)
            C_snk = inst.wc[t_snk]
            for msink in range(n_snk):
                idx, lo = msink, 0                 # lo = valid lower bound of idx
                for q in range(len(path) - 1, 0, -1):
                    tp_, tc_ = path[q - 1], path[q]
                    e = emap[(tp_, tc_)]
                    np_, mc = inst.n_jobs(tp_), inst.n_jobs(tc_)
                    lo_n = -self.K[e] + (lo // mc) * np_
                    if isinstance(idx, int):
                        nxt = sig_ext(e, idx)
                    else:
                        lst = [sig_ext(e, l) for l in range(lo, mc)]
                        nxt = m.NewIntVar(lo_n, np_, f"bc{ci}_{msink}_{q}")
                        m.AddElement(idx - lo, lst, nxt)
                    idx, lo = nxt, lo_n
                if isinstance(idx, int):
                    src = s_ext(t_src, idx)
                else:
                    lst = [s_ext(t_src, i) for i in range(lo, inst.n_jobs(t_src))]
                    src = m.NewIntVar(-BIG, BIG, f"src{ci}_{msink}")
                    m.AddElement(idx - lo, lst, src)
                if opts.da == "sink":
                    fin = self.s[t_snk][msink] + C_snk
                else:
                    fin = s_ext(t_snk, msink + 1) + C_snk
                da = fin - src
                self.da_terms.append((ci, msink, da))
                if opts.da_bounds:
                    m.Add(da <= L - 1)
        if opts.objective == "min_maxda" and self.da_terms:
            mx = m.NewIntVar(-BIG, BIG, "maxda")
            for _, _, da in self.da_terms:
                m.Add(mx >= da)
            m.Minimize(mx)
            self.obj = mx
        elif opts.objective == "min_slack" and self.da_terms:
            # minimise max_c (DA_c - L_c): feasible for the bounds iff optimum <= -1
            mx = m.NewIntVar(-BIG, BIG, "slack")
            for ci, _, da in self.da_terms:
                m.Add(mx >= da - inst.chains[ci][1])
            m.Minimize(mx)
            self.obj = mx

    # ------------------------------------------------------------------------------
    def _da_propagate(self, emap):
        """Source-start PROPAGATION encoding of the data age.

        For every chain prefix (path[0..q]) and every job l of task path[q] a
        time variable S[prefix][l] = start of the SOURCE job of that job's
        backward chain along the prefix:
            S[(t0,)][k]      = s[t0][k]
            S[prefix+c][l]   = Element(sigma[e][l] + K, [S[prefix][i] for i in -K..np-1])
        with periodic copies S[prefix][i<0] = S[prefix][i+np] - hp. Prefixes
        shared by several chains are built once. Lists are short (np + K) and
        the variables carry TIME domains, so bound propagation of DA <= L - 1
        reaches back into the sigma domains (the index-nesting encoding only
        propagates on indices)."""
        inst, m, hp, BIG = self.inst, self.m, self.inst.hp, self.BIG
        S = {}

        def get(prefix):
            if prefix in S:
                return S[prefix]
            if len(prefix) == 1:
                t = prefix[0]
                S[prefix] = list(self.s[t])
                return S[prefix]
            prev = get(prefix[:-1])
            p, c = prefix[-2], prefix[-1]
            e = emap[(p, c)]
            np_, mc, K = inst.n_jobs(p), inst.n_jobs(c), self.K[e]
            lst = [prev[i + np_] - hp for i in range(-K, 0)] + list(prev)
            out = []
            for l in range(mc):
                if self.sigma[e][l] is None:                    # reads nothing: no chain
                    out.append(BIG)
                    continue
                v = m.NewIntVar(-BIG, BIG, f"S{len(prefix)}_{c}_{l}")
                m.AddElement(self.sigma[e][l] + K, lst, v)
                out.append(v)
            S[prefix] = out
            return out

        for ci, (path, L) in enumerate(inst.chains):
            t_snk = path[-1]
            C_snk = inst.wc[t_snk]
            src = get(tuple(path))
            for msink in range(inst.n_jobs(t_snk)):
                if self.opts.da == "sink":
                    fin = self.s[t_snk][msink] + C_snk
                else:
                    n = inst.n_jobs(t_snk)
                    fin = (self.s[t_snk][msink + 1] + C_snk if msink + 1 < n
                           else self.s[t_snk][0] + C_snk + hp)
                da = fin - src[msink]
                self.da_terms.append((ci, msink, da))
                if self.opts.da_bounds:
                    m.Add(da <= L - 1)

    def add_hint(self, starts=None, sigma=None):
        """Warm start: starts[t][k] and/or sigma[e][l] values (any source; values
        outside a variable's domain are skipped)."""
        n_h = 0
        if starts is not None:
            for t, row in enumerate(self.s):
                for k, v in enumerate(row):
                    val = starts[t][k]
                    if val is not None:
                        self.m.AddHint(v, int(val))
                        n_h += 1
        if sigma is not None:
            for e, sig in enumerate(self.sigma):
                for l, v in enumerate(sig):
                    val = sigma[e][l]
                    if v is not None and val is not None and val in self.sigma_doms[e][l]:
                        self.m.AddHint(v, int(val))
                        n_h += 1
        return n_h

    def solve(self, time_limit=60.0, workers=8, seed=0):
        if self.infeasible:
            return "INFEASIBLE", 0.0, None
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = time_limit
        solver.parameters.num_workers = workers
        solver.parameters.random_seed = seed
        t0 = time.perf_counter()
        st = solver.Solve(self.m)
        dt = time.perf_counter() - t0
        name = solver.StatusName(st)
        sol = None
        if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            sol = self.extract(solver)
            if self.opts.objective != "none":
                sol.objective = solver.ObjectiveValue()
                sol.bound = solver.BestObjectiveBound()
        return name, dt, sol

    def extract(self, solver):
        inst = self.inst
        starts = [[solver.Value(v) for v in row] for row in self.s]
        sigma = [[(None if v is None else solver.Value(v)) for v in sig] for sig in self.sigma]
        hops = []
        for e, hs in enumerate(self.hops):
            d = {}
            for k, row in hs.items():
                pr = self.pres[e][k]
                if pr is None or solver.Value(pr):
                    d[k] = [solver.Value(h) for h in row]
            hops.append(d)
        return Solution(starts, sigma, hops)


@dataclass
class Solution:
    starts: list
    sigma: list
    hops: list
    objective: float = None
    bound: float = None

    def start_of(self, inst, t, i):
        n = inst.n_jobs(t)
        w = i // n
        return self.starts[t][i - w * n] + w * inst.hp

    def read_of(self, inst, e, l):
        p, c = inst.edges[e]
        np_, mc = inst.n_jobs(p), inst.n_jobs(c)
        w = l // mc
        v = self.sigma[e][l - w * mc]
        return None if v is None else v + w * np_

    def backward_chain(self, inst, path, msink):
        """Jobs of the backward chain, or None if it hits a consumer that reads nothing."""
        emap = inst.edge_index()
        idx, jobs = msink, [msink]
        for q in range(len(path) - 1, 0, -1):
            idx = self.read_of(inst, emap[(path[q - 1], path[q])], idx)
            if idx is None:
                return None
            jobs.append(idx)
        return jobs[::-1]

    def max_da(self, inst: Instance, da="sink"):
        """max DA per chain, recomputed from sigma + starts."""
        out = []
        for path, L in inst.chains:
            worst = None
            t = path[-1]
            for msink in range(inst.n_jobs(t)):
                bc = self.backward_chain(inst, path, msink)
                if bc is None:
                    continue
                src = self.start_of(inst, path[0], bc[0])
                if da == "sink":
                    fin = self.starts[t][msink] + inst.wc[t]
                else:
                    fin = self.start_of(inst, t, msink + 1) + inst.wc[t]
                v = fin - src
                worst = v if worst is None else max(worst, v)
            out.append(worst)
        return out


# ---------------------------------------------------------------------------------
# independent verifier
# ---------------------------------------------------------------------------------

def verify(inst: Instance, sol: Solution, opts: Options = None) -> List[str]:
    """Return a list of violations (empty = the solution is a valid realization)."""
    opts = opts or Options()
    errs = []
    hp = inst.hp
    busy: Dict[str, list] = {}
    for t, row in enumerate(sol.starts):
        T, C = inst.per[t], inst.wc[t]
        for k, s in enumerate(row):
            if not (k * T <= s and s + C <= (k + 1) * T):
                errs.append(f"job {t}.{k} outside window: s={s}")
            if k and s < row[k - 1] + C:
                errs.append(f"job {t}.{k} before predecessor")
            busy.setdefault(inst.cu[t], []).append((s, s + C, (t, k)))
    for cu, ivs in busy.items():
        ivs.sort()
        for a, b in zip(ivs, ivs[1:]):
            if b[0] < a[1]:
                errs.append(f"CU {cu} overlap {a[2]} {b[2]}")
    # frames + avail (this HP's producers)
    avail = []
    link_use: Dict[tuple, list] = {}
    for e, (p, c) in enumerate(inst.edges):
        route = () if opts.ignore_net else inst.route(e)
        av = {}
        for k in range(inst.n_jobs(p)):
            fin = sol.starts[p][k] + inst.wc[p]
            if not route:
                av[k] = fin
                continue
            hs = sol.hops[e].get(k)
            if hs is None:
                if opts.send == "all":
                    errs.append(f"frame e{e} P{k} missing under send=all")
                continue
            t_prev = fin
            for h, link in zip(hs, route):
                if h < t_prev:
                    errs.append(f"frame e{e} P{k} hop {link} starts before ready")
                ph = (h - inst.ports[link] - inst.q_off[inst.queue[e]]) % inst.TG
                if not (0 <= ph <= inst.OPEN - TAU):
                    errs.append(f"frame e{e} P{k} hop {link} outside GCL window")
                link_use.setdefault(link, []).append((h % hp, h % hp + TAU, (e, k)))
                t_prev = h + TAU
            av[k] = t_prev
        avail.append(av)
    for link, ivs in link_use.items():
        ivs.sort()
        for a, b in zip(ivs, ivs[1:]):
            if b[0] < a[1]:
                errs.append(f"link {link} frame overlap (mod hp) {a[2]} {b[2]}")

    def av_ext(e, i):
        np_ = inst.n_jobs(inst.edges[e][0])
        w = i // np_
        base = avail[e].get(i - w * np_)
        if base is None:
            return None
        return base + w * hp

    # reads
    for e, (p, c) in enumerate(inst.edges):
        de = inst.data_edge(e)
        np_ = inst.n_jobs(p)
        prev = None
        for l, i in enumerate(sol.sigma[e]):
            lat = de.p_latest(l)
            if i is None:
                lo_ok = max(-min(KBACK, np_) if opts.wrap_reads else 0,
                            p_oldest_unclamped(de, l) if opts.domain == "analytic" else -10 ** 9)
                if lo_ok <= lat:
                    errs.append(f"e{e} C{l} reads nothing but window non-empty")
                continue
            if not opts.wrap_reads and i < 0:
                errs.append(f"e{e} C{l} reads previous-HP P{i} with wrap_reads off")
            if i < -min(KBACK, np_) or i > lat:
                errs.append(f"e{e} C{l} reads P{i} outside window [-K,{lat}]")
            if opts.domain == "analytic" and i < p_oldest_unclamped(de, l):
                errs.append(f"e{e} C{l} reads P{i} below freshness floor")
            if opts.order_preserving and prev is not None and i < prev:
                errs.append(f"e{e} not order-preserving at C{l}")
            prev = i
            a = av_ext(e, i)
            if a is None:
                errs.append(f"e{e} C{l} reads P{i} whose frame was not sent")
                continue
            if sol.starts[c][l] < a:
                errs.append(f"e{e} C{l} starts before P{i} available ({sol.starts[c][l]} < {a})")
            if opts.comm == "implicit" and not route:
                nxt = av_ext(e, i + 1)
                if nxt is not None and sol.starts[c][l] > nxt:
                    errs.append(f"e{e} C{l} reads P{i} already overwritten by P{i+1}")
    # DA
    for (path, L), mx in zip(inst.chains, sol.max_da(inst, opts.da)):
        if opts.da_bounds and mx is not None and mx >= L:
            errs.append(f"chain {path} max DA {mx} >= L={L}")
    return errs


# ---------------------------------------------------------------------------------
if __name__ == "__main__":
    rng = random.Random(1)
    for per in [(10, 20, 40), (10, 30, 50), (30, 20, 20, 10), (10, 30, 50, 100, 30),
                (10, 10, 30, 50, 100, 30, 50)]:
        inst = draw_chain_instance(per, rng)
        for comm, wrap in (("implicit", True), ("implicit", False), ("buffered", True)):
            opts = Options(comm=comm, wrap_reads=wrap, objective="min_maxda")
            mdl = Model(inst, opts)
            name, dt, sol = mdl.solve(time_limit=30)
            extra = ""
            if sol is not None:
                errs = verify(inst, sol, opts)
                extra = (f" maxDA={sol.max_da(inst)} obj={sol.objective:g} bound={sol.bound:g} "
                         f"negreads={sum(1 for sg in sol.sigma for v in sg if v < 0)} "
                         f"verify={'OK' if not errs else errs[:3]}")
            print(f"{per} hp={inst.hp} L={inst.chains[0][1]} ecu={inst.ecu} "
                  f"remote={inst.n_remote()} comm={comm} wrap={wrap}: {name} {dt:.2f}s{extra}")
