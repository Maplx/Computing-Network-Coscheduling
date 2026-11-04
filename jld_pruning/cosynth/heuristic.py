"""Constructive baselines for the co-synthesis problem (the "Layer-1" way).

simulate(inst, rule): non-preemptive data-aware EDF per computing unit + greedy
frame placement into the fixed GCL windows (first free slot per hop, per-link
occupancy), run over SIM_HPS hyperperiods; the LAST hyperperiod is evaluated
(steady state) -> (feasible, per-chain max DA, sigma of the last HP).

JLD rules (which producer job a consumer job waits for / reads):
  "latest-release" : src/dependency_builder's rule -- the latest producer whose
                     RELEASE <= the consumer's release (previous HP allowed).
  "freshest"       : the analytic p_latest -- the freshest producer that can
                     still finish (best case) before the consumer's latest start.
  "induced"        : implicit communication -- the consumer starts at its
                     release (subject to EDF) and reads whatever value is
                     available at its start; the JLD is an OUTPUT.
Data age is evaluated with the "sink" convention on the induced/assigned reads.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import heapq
from typing import Dict, List, Tuple

from cosynth import Instance, TAU

SIM_HPS = 3


def _next_slot(inst, link, q, t, used):
    """Earliest free unit slot >= t inside queue q's GCL windows on link."""
    base = inst.ports[link] + inst.q_off[q]
    TG, OPEN = inst.TG, inst.OPEN
    # candidate starts: base + n*TG + ofs
    n = (t - base) // TG - 1
    while True:
        for ofs in range(OPEN - TAU + 1):
            s = base + n * TG + ofs
            if s >= t and (link, s) not in used:
                return s
        n += 1


def simulate(inst: Instance, rule: str = "latest-release", da: str = "sink"):
    hp = inst.hp
    nT = len(inst.per)
    horizon = SIM_HPS * hp
    emap = inst.edge_index()
    in_edges: Dict[int, List[int]] = {t: [] for t in range(nT)}
    out_edges: Dict[int, List[int]] = {t: [] for t in range(nT)}
    for e, (p, c) in enumerate(inst.edges):
        in_edges[c].append(e)
        out_edges[p].append(e)
    # job bookkeeping over the whole horizon (job index = global index k, t = k*T)
    finish: Dict[Tuple[int, int], int] = {}          # (task, k) -> finish time
    avail: Dict[Tuple[int, int, int], int] = {}      # (edge, producer k) -> arrival at consumer ECU
    sigma: Dict[Tuple[int, int], int] = {}           # (edge, consumer k) -> producer k read
    used = set()                                     # (link, slot start)
    n_jobs = [horizon // inst.per[t] for t in range(nT)]
    nxt = [0] * nT                                   # next job index per task (in order)

    def assigned_producer(e, k):
        p, c = inst.edges[e]
        Tp, Tc = inst.per[p], inst.per[c]
        if rule == "latest-release":
            return (k * Tc) // Tp                    # latest release <= consumer release
        if rule == "freshest":
            return min(((k + 1) * Tc - inst.wc[p] - inst.wc[c]) // Tp, 10 ** 9)
        raise ValueError(rule)

    def ready_time(t, k):
        """Earliest start of job k of task t under the rule (None = not yet known)."""
        r = k * inst.per[t]
        if rule == "induced":
            return r
        best = r
        for e in in_edges[t]:
            i = assigned_producer(e, k)
            if i < 0:
                continue                             # before the first producer: reads init
            a = avail.get((e, i))
            if a is None:
                return None
            best = max(best, a)
        return best

    # JLD-designated flows: for the assignment rules the readers are known in advance,
    # so only producer jobs read by some consumer transmit (one frame, shared)
    designated = None
    if rule != "induced":
        designated = set()
        for e, (p, c) in enumerate(inst.edges):
            for k in range(n_jobs[c]):
                designated.add((e, assigned_producer(e, k)))
    cus = sorted(set(inst.cu))
    cu_tasks = {cu: [t for t in range(nT) if inst.cu[t] == cu] for cu in cus}
    cu_free = {cu: 0 for cu in cus}
    total = sum(n_jobs)
    done = 0
    while done < total:
        best = None
        for cu in cus:
            for t in cu_tasks[cu]:
                k = nxt[t]
                if k >= n_jobs[t]:
                    continue
                rt = ready_time(t, k)
                if rt is None:
                    continue
                st = max(rt, cu_free[cu])
                key = (st, (k + 1) * inst.per[t], t)
                if best is None or key < best[0]:
                    best = (key, cu, t, k, st)
        if best is None:
            return False, None, None, None           # deadlock (dependency never satisfied)
        _, cu, t, k, st = best
        f = st + inst.wc[t]
        finish[(t, k)] = f
        cu_free[cu] = f
        nxt[t] += 1
        done += 1
        # record what this job READ (induced: latest available at its start)
        for e in in_edges[t]:
            p = inst.edges[e][0]
            if rule == "induced":
                i = -1
                # producers with avail <= st (scan back from the freshest possible)
                cand = (st // inst.per[p]) + 1
                while cand >= 0:
                    a = avail.get((e, cand))
                    if a is not None and a <= st:
                        i = cand
                        break
                    cand -= 1
                sigma[(e, k)] = i
            else:
                sigma[(e, k)] = assigned_producer(e, k)
        # transmit outputs
        for e in out_edges[t]:
            route = inst.route(e)
            if not route:
                avail[(e, k)] = f
                continue
            if designated is not None and (e, k) not in designated:
                continue                                 # not read by anyone: no flow
            tt = f
            for link in route:
                s = _next_slot(inst, link, inst.queue[e], tt, used)
                used.add((link, s))
                tt = s + TAU
            avail[(e, k)] = tt
    # evaluate the LAST hyperperiod
    lo = (SIM_HPS - 1) * hp
    feasible = True
    for t in range(nT):
        T = inst.per[t]
        for k in range(lo // T, horizon // T):
            if finish[(t, k)] > (k + 1) * T:
                feasible = False
    maxda = []
    for path, L in inst.chains:
        worst = None
        t = path[-1]
        for k in range(lo // inst.per[t], horizon // inst.per[t]):
            idx, ok = k, True
            for q in range(len(path) - 1, 0, -1):
                e = emap[(path[q - 1], path[q])]
                idx = sigma.get((e, idx), -1)
                if idx < 0:
                    ok = False
                    break
            if not ok:
                continue
            s_src = finish[(path[0], idx)] - inst.wc[path[0]]
            if da == "sink":
                fin = finish[(t, k)]
            else:
                fin = finish.get((t, k + 1), finish[(t, k)] + inst.per[t])
            v = fin - s_src
            worst = v if worst is None else max(worst, v)
        maxda.append(worst)
    last_starts = [[finish[(t, k)] - inst.wc[t] - lo
                    for k in range(lo // inst.per[t], horizon // inst.per[t])] for t in range(nT)]
    last_sigma = [[sigma.get((e, k), -1) - (lo // inst.per[inst.edges[e][0]])
                   for k in range(lo // inst.per[inst.edges[e][1]], horizon // inst.per[inst.edges[e][1]])]
                  for e in range(len(inst.edges))]
    return feasible, maxda, last_sigma, last_starts


if __name__ == "__main__":
    import random
    from cosynth import draw_chain_instance, Model, Options
    rng = random.Random(5)
    for per in [(10, 20, 40), (10, 30, 50), (30, 20, 20, 10), (10, 30, 50, 100, 30),
                (10, 10, 30, 50, 100, 30, 50)]:
        inst = draw_chain_instance(per, rng)
        line = f"{per} L={inst.chains[0][1]} rem={inst.n_remote()}:"
        for rule in ("latest-release", "freshest", "induced"):
            ok, mda, _, _ = simulate(inst, rule)
            line += f"  {rule}: feas={ok} maxDA={mda}"
        o = Options(da_bounds=False, objective="min_maxda")
        _, _, sol = Model(inst, o).solve(time_limit=30)
        line += f"  | exact DA*={sol.objective if sol else None}"
        print(line)
