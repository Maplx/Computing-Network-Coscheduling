"""Baseline: McLean, Juul Hansen, Pop, Craciunas, "Configuring ADAS Platforms for Automotive Applications Using
Metaheuristics" (Frontiers in Robotics and AI 8:762227, 2022): Simulated Annealing over task/flow offsets and local
deadlines, a List-Scheduling heuristic that places the flows and the communicating tasks jointly (Alg. 1: every
frame ASAP in its feasible region, lower bound eq. 6, period blocking Alg. 2, next frame eq. 7, backtracking), an
EDF simulation for the remaining tasks (Alg. 3) and the cost function of eqs. 2-5 (w1..w4 = 10000, 40000, 10000,
60000).  Run AS PUBLISHED on our instances: no JLDs, the method only sees tasks, flows (sender/receiver, period,
size, route), chains and their bounds.  The task-to-core mapping is part of the problem here, so the SwapTasks move
is disabled and the mapping is the given one.

`strict=True` (default) follows the paper literally wherever it says something:
* chain latency = eq. (1): for every instance of the first task there must be instances of the following tasks,
  each starting after the previous one has finished (after its frame has arrived, for a flow), whose last one
  finishes within L; the latency of the chain is the largest such span over the source instances;
* a receiving task cannot start before its input frame has arrived: with one period-relative offset per task (the
  paper's schedule table), the receiver's offset is at least the flow's relative delivery time; a receiver that
  is already placed earlier than that makes the flow unschedulable (LS cannot move a placed task);
* flows in deadline order (deadline = period), ties by period, then name; the sender and the receiver of a flow are
  placed when the flow is scheduled ("virtual frames"); a task already placed keeps its offset.
What the paper leaves open and the setting forces: offsets are period-relative as in the paper and deadlines stay
at the period boundary (our implicit deadline); jobs are non-preemptive here (the paper allows design-time
preemption at the macrotick), so the EDF simulation is non-preemptive (a ready job starts if it also fits before
the next reservation of its core, otherwise the next fitting job in EDF order); there are no jitter constraints
(rho_J = 0); the SA cooling parameters are not given in the paper (ParamILS-tuned), ours are t0 = 500, 0.995,
reheat at 1.

`strict=False` is the earlier, more generous reading (data age instead of eq. 1, a receiver that cannot be served
in time uses the previous frame, flows ordered so that a task's inputs are placed before its outputs).

Blocking.  `iso=False` (the paper): a frame blocks its link for its transmission interval in every period (Alg. 2
as printed: link congestion); `iso=True` (diagnostic variant): in addition frames of different flows in the same
egress queue of a switch port may not be in the queue at the same time (Craciunas et al. 2016), with backtracking
over the previous hops.

Protocol.  The SA returns its first solution that satisfies all its own constraints (chi true), the paper's
"return once a feasible solution is found" mode; `ok` = the referee accepts that schedule and `time` is the time
to find it.  The search continues within the budget; `ok_any` = some self-valid solution is accepted.
"""
from __future__ import annotations
import bisect
import math
import random
import time

import common  # noqa: F401
from common import job, hop
from verifier import verify_schedule, actual_reads, data_ages

W1, W2, W3, W4 = 10000, 40000, 10000, 60000
INF = float("inf")


class Occ:
    """sorted, non-overlapping occupied intervals of one resource over [0, hp)."""
    __slots__ = ("a", "b")

    def __init__(self):
        self.a, self.b = [], []

    def conflict(self, s, e):
        i = bisect.bisect_right(self.a, s) - 1
        if i >= 0 and self.b[i] > s:
            return (self.a[i], self.b[i])
        if i + 1 < len(self.a) and self.a[i + 1] < e:
            return (self.a[i + 1], self.b[i + 1])
        return None

    def add(self, s, e):
        i = bisect.bisect_right(self.a, s)
        j = i
        if i > 0 and self.b[i - 1] > s:
            i -= 1
            s, e = self.a[i], max(e, self.b[i])
        while j < len(self.a) and self.a[j] < e:
            e = max(e, self.b[j]); j += 1
        self.a[i:j] = [s]
        self.b[i:j] = [e]

    def intervals(self):
        return list(zip(self.a, self.b))


def _fit(o, lb, length, T, n, ub):
    """smallest period-relative offset phi in [lb, ub] whose n occurrences i*T+phi .. +length are free in `o`."""
    phi = lb
    while phi <= ub:
        for i in range(n):
            s = i * T + phi
            c = o.conflict(s, s + length)
            if c:
                phi = c[1] - i * T
                break
        else:
            return phi
    return None


def _depths(inst):
    preds = {t: [] for t in inst.tasks}
    for f in inst.flows.values():
        preds[f.dst].append(f.src)
    for a, b in inst.locals.values():
        preds[b].append(a)
    depth = {t: 0 for t in inst.tasks}
    for _ in range(len(inst.tasks) + 1):
        changed = False
        for t, ps in preds.items():
            d = max((depth[p] + 1 for p in ps), default=0)
            if d != depth[t]:
                depth[t] = d; changed = True
        if not changed:
            break
    return depth


class McLean:
    def __init__(self, si, iso=False, strict=True, order=None):
        """order: "period" = flows by sender period (deadline order, the paper's Alg. 1), "depth" = a task's
        incoming flows before its outgoing ones (sender depth in the task graph, then period); default
        "period" for strict, "depth" for lenient."""
        self.si = si
        self.inst = si.inst
        self.iso = iso
        self.strict = strict
        self.flow_order = order or ("period" if strict else "depth")
        inst = self.inst
        if self.flow_order == "period":
            self.order = sorted(inst.flows.values(), key=lambda f: (inst.tasks[f.src].T, inst.tasks[f.src].T, f.name))
        else:
            depth = _depths(inst)
            self.order = sorted(inst.flows.values(), key=lambda f: (depth[f.src], inst.tasks[f.src].T, f.name))
        self.n_in = {t: 0 for t in inst.tasks}
        for f in inst.flows.values():
            self.n_in[f.dst] += 1
        self.n_gamma = len(inst.tasks) + len(inst.flows)

    # ---------------------------------------------------------------- list scheduling (Sec. 4.3)
    def list_schedule(self, off_task, off_flow):
        inst, hp, iso, strict = self.inst, self.inst.hp, self.iso, self.strict
        core_occ, link_occ, q_occ = {}, {}, {}
        placed, hops, fails = {}, {}, []
        pending_lb = {}
        left = dict(self.n_in)

        def occ(d, key):
            o = d.get(key)
            if o is None:
                o = d[key] = Occ()
            return o

        def place_task(t, lb):
            tk = inst.tasks[t]
            phi = _fit(occ(core_occ, tk.cu), lb, tk.C, tk.T, inst.n(t), tk.T - tk.C)
            if phi is None:
                fails.append(t)
                return None
            placed[t] = phi
            o = occ(core_occ, tk.cu)
            for i in range(inst.n(t)):
                o.add(i * tk.T + phi, i * tk.T + phi + tk.C)
            return phi

        for f in self.order:
            A, B = f.src, f.dst
            TA, TB = inst.tasks[A], inst.tasks[B]
            T, n, L = TA.T, inst.n(A), f.length
            if A not in placed:
                if A in fails or place_task(A, off_task[A]) is None:
                    fails.append(f.name); left[B] -= 1
                    if not strict and left[B] == 0 and B not in placed:
                        place_task(B, pending_lb.get(B, off_task[B]))
                    continue
            phiA = placed[A]
            route = f.route
            lbs = [max(phiA + TA.C, off_flow[f.name])] + [0] * (len(route) - 1)
            phis = [None] * len(route)
            j, steps, ok = 0, 0, True
            while 0 <= j < len(route):
                steps += 1
                if steps > 500:
                    ok = False; break
                link = route[j]
                # hop offsets are absolute (relative to the sender's period 0) and may run into the following
                # period(s); the link is blocked periodically at the offset modulo T (Alg. 2).  10-30 fix: before,
                # every hop had to lie in [lb, T - L], i.e. the whole store-and-forward path had to finish inside the
                # sender's period, a flow deadline our problem does not have (the referee only checks the chain
                # bounds) and which left multi-hop flows with capped frames no slack at all.
                base = (lbs[j] // T) * T
                phi = _fit(occ(link_occ, link), lbs[j] - base, L, T, n, T - L)
                if phi is None:
                    phi = _fit(occ(link_occ, link), 0, L, T, n, T - L)      # wrap into the next period
                    base += T
                if phi is None:
                    ok = False; break                 # the link has no free slot of length L at all
                phi += base
                block = None
                if iso and j > 0 and link in inst.switch_links:
                    arr = phis[j - 1] + L
                    qo = occ(q_occ, (link, f.queue))
                    for i in range(n):
                        c = qo.conflict(i * T + arr, i * T + phi + L)
                        if c:
                            block = c[1] - i * T; break
                if block is not None:               # queue taken by another flow: arrive after it -> backtrack
                    lbs[j - 1] = max(lbs[j - 1], block - L)
                    phis[j - 1] = None
                    j -= 1
                    continue
                phis[j] = phi
                if j + 1 < len(route):
                    lbs[j + 1] = phi + L
                j += 1
            left[B] -= 1
            if not ok:
                fails.append(f.name)
            else:
                for j, link in enumerate(route):
                    hops[(f.name, link)] = phis[j]            # absolute; frame k of the flow is at k*T + phi
                    o = occ(link_occ, link)
                    pm = phis[j] % T
                    for i in range(n):
                        o.add(i * T + pm, i * T + pm + L)
                    if iso and j > 0 and link in inst.switch_links:
                        qo = occ(q_occ, (link, f.queue))
                        arr = phis[j - 1] + L
                        for i in range(n):
                            qo.add(i * T + arr, i * T + phis[j] + L)
                arr_rel = phis[-1] + L
                if strict:
                    # the receiving task cannot start before its input frame has arrived: one period-relative
                    # offset per task -> the receiver's offset is at least the flow's relative delivery time.
                    # arr_rel is relative to the SENDER's period; the receiver job in whose period the frame
                    # arrives starts at arr_rel mod T_B at the earliest (10-30 fix: before, arr_rel was compared
                    # with the receiver's offset directly, which made every slow -> fast flow with
                    # arr_rel > T_B - C_B unschedulable and McLean 0 % on multi-rate instances)
                    arr_B = arr_rel % TB.T
                    if B in placed:
                        if placed[B] < arr_B:
                            fails.append(f.name)
                    elif B not in fails:
                        place_task(B, max(off_task[B], arr_B))
                else:
                    lbB = pending_lb.get(B, off_task[B])
                    for l in range(inst.n(B)):
                        wait = ((l * TB.T) // T) * T + arr_rel
                        if wait <= (l + 1) * TB.T - TB.C:
                            lbB = max(lbB, wait - l * TB.T)
                    pending_lb[B] = lbB
            if not strict and left[B] == 0 and B not in placed and B not in fails:
                place_task(B, pending_lb.get(B, off_task[B]))
        return placed, hops, core_occ, fails

    # ---------------------------------------------------------------- EDF simulation (Sec. 4.4, non-preemptive)
    def edf(self, off_task, dl, placed, core_occ):
        inst, hp = self.inst, self.inst.hp
        starts = {}
        missed = []
        by_core = {}
        for t in inst.tasks.values():
            if t.name in placed:
                continue
            by_core.setdefault(t.cu, []).append(t)
        for cu, tasks in by_core.items():
            res = core_occ[cu].intervals() if cu in core_occ else []
            jobs = []
            for t in tasks:
                for k in range(inst.n(t.name)):
                    r = k * t.T + off_task[t.name]
                    jobs.append((r, min(r + dl[t.name], (k + 1) * t.T), t.C, (k + 1) * t.T, t.name, k))
            jobs.sort()
            ready, ri, pi, t = [], 0, 0, 0
            while ri < len(jobs) or ready:
                while ri < len(jobs) and jobs[ri][0] <= t:
                    j = jobs[ri]; ri += 1
                    bisect.insort(ready, (j[1], j[0], j[4], j[5], j[2]))
                while pi < len(res) and res[pi][1] <= t:
                    pi += 1
                if pi < len(res) and res[pi][0] <= t:
                    t = res[pi][1]; continue
                nxt = res[pi][0] if pi < len(res) else INF
                started = False
                for idx, (ld, r, name, k, C) in enumerate(ready):
                    if t + C <= nxt:
                        ready.pop(idx)
                        starts[job(name, k)] = t
                        if t + C > (k + 1) * inst.tasks[name].T:
                            missed.append((name, t + C - (k + 1) * inst.tasks[name].T))
                        t += C
                        started = True
                        break
                if started:
                    continue
                nr = jobs[ri][0] if ri < len(jobs) else INF
                t2 = min(nr, nxt)
                if t2 == INF:
                    break
                t = t2
            for (ld, r, name, k, C) in ready:
                missed.append((name, INF))
        return starts, missed

    # ---------------------------------------------------------------- chain latency
    def _avail(self, sched, e, task, k, m):
        """instant at which the data of job (task, k) in hyperperiod copy m is available to the next task of the
        chain: the frame's delivery for a flow, the job's finish for a local edge."""
        inst, hp = self.inst, self.inst.hp
        if e in inst.flows:
            f = inst.flows[e]
            return sched[hop(e, k, f.route[-1])] + f.length + m * hp
        return sched[job(task, k)] + inst.tasks[task].C + m * hp

    def reaction_latency(self, sched):
        """eq. (1) of the paper, per chain: the largest, over the instances of the first task, of
        end(last instance) - start(first instance) along the earliest in-order chain of instances."""
        inst, hp = self.inst, self.inst.hp
        lat = {}
        for name, tasks, edges, L in self.si.chains:
            worst = 0
            src = tasks[0]
            for x in range(inst.n(src)):
                t_start = sched[job(src, x)]
                ready = self._avail(sched, edges[0], src, x, 0)
                span = None
                for q in range(1, len(tasks)):
                    tj = tasks[q]
                    nj = inst.n(tj)
                    found = None
                    m0 = max(0, ready // hp - 1)
                    for m in range(m0, m0 + 4):
                        cands = [(sched[job(tj, k)] + m * hp, k, m) for k in range(nj) if sched[job(tj, k)] + m * hp >= ready]
                        if cands:
                            found = min(cands); break
                    if found is None:
                        break
                    s_y, k_y, m_y = found
                    if q == len(tasks) - 1:
                        span = s_y + inst.tasks[tj].C - t_start
                    else:
                        ready = self._avail(sched, edges[q], tj, k_y, m_y)
                worst = max(worst, span if span is not None else INF)
            lat[name] = worst
        return lat

    def planned_data_age(self, sched):
        inst, si = self.inst, self.si
        hp, hps = inst.hp, 6
        delivered = {}
        for f in inst.flows.values():
            last = f.route[-1]
            for k in range(inst.nf(f.name)):
                for m in range(hps):
                    delivered[(f.name, k, m)] = sched[hop(f.name, k, last)] + f.length + m * hp
        reads = actual_reads(inst, sched, delivered, hps)
        ages = data_ages(inst, si.chains, sched, reads, hps - 1)
        return {name: max((ages[(name, l)][0] for l in range(inst.n(tasks[-1]))), default=0)
                for name, tasks, edges, L in si.chains}

    # ---------------------------------------------------------------- evaluation: schedule + cost (eqs. 2-5)
    def evaluate(self, sol):
        off_task, off_flow, dl = sol
        inst, si = self.inst, self.si
        placed, hops, core_occ, fails = self.list_schedule(off_task, off_flow)
        starts, missed = self.edf(off_task, dl, placed, core_occ)
        sched = {}
        for t, phi in placed.items():
            T = inst.tasks[t].T
            for k in range(inst.n(t)):
                sched[job(t, k)] = k * T + phi
        sched.update(starts)
        for (fn, link), phi in hops.items():
            f = inst.flows[fn]
            T = inst.tasks[f.src].T
            for k in range(inst.nf(fn)):
                sched[hop(fn, k, link)] = k * T + phi
        # rho_D (eq. 4): tasks and flows, violation clamped to [0, D] and divided by D
        viol = 0.0
        late_tasks = {}
        for name, v in missed:
            late_tasks[name] = max(late_tasks.get(name, 0), v)
        for t in inst.tasks.values():
            if t.name in late_tasks:
                viol += min(1.0, late_tasks[t.name] / t.T)
            elif t.name in fails:
                viol += 1.0
        for f in inst.flows.values():
            if f.name in fails:
                viol += 1.0
        rho_D = viol / self.n_gamma * W3
        complete = not fails and not missed
        lat = {}
        if complete:
            lat = self.reaction_latency(sched) if self.strict else self.planned_data_age(sched)
            v = 0.0
            for name, tasks, edges, L in si.chains:
                v += 1.0 if lat[name] == INF else min(1.0, max(0.0, lat[name] - L) / L)
            rho_N = v / len(si.chains) * W2
        else:
            rho_N = W2
        chi = complete and rho_N == 0 and rho_D == 0
        if chi:
            cost = sum(lat[name] / L for name, tasks, edges, L in si.chains) / len(si.chains) * W1
        else:
            cost = W1 + rho_N + rho_D
        return cost, chi, (sched if complete else None), lat


def run_mclean(si, budget=60.0, fifo=True, iso=False, strict=True, seed=0, t0=500.0, cooling=0.995, t_min=1.0,
               max_referee=60, order=None):
    inst = si.inst
    rng = random.Random(seed)
    m = McLean(si, iso=iso, strict=strict, order=order)
    tstart = time.perf_counter()
    name = ("mclean_iso" if iso else "mclean") + ("" if strict else "_lenient")
    out = {"method": name, "ok": False, "ok_any": False, "reason": "", "time": 0.0,
           "iterations": 0, "self_valid": 0, "referee_checked": 0, "referee_pass": 0, "t_first_valid": None,
           "t_first_ok": None, "first_valid_referee": None}
    tasks = list(inst.tasks.values())
    flows = list(inst.flows.values())
    # Greedy initial solution (Sec. 4.2): all offsets 0, local deadlines = the deadlines
    sol = ({t.name: 0 for t in tasks}, {f.name: 0 for f in flows}, {t.name: t.T for t in tasks})
    cur_cost, cur_chi, cur_sched, _ = m.evaluate(sol)
    best = (cur_cost, sol)
    temp = t0
    seen_valid = set()
    first = None

    def consider(chi, sched, cost):
        """a self-valid solution: the method's output (first one) and the generous variant (any)."""
        nonlocal first
        out["self_valid"] += 1
        key = tuple(sorted(sched.items()))
        h = hash(key)
        if h in seen_valid:
            return
        seen_valid.add(h)
        now = time.perf_counter() - tstart
        if first is None:
            out["t_first_valid"] = now
        if out["ok_any"] or out["referee_checked"] >= max_referee:
            if first is None:
                first = (sched, None)
            return
        out["referee_checked"] += 1
        r = verify_schedule(inst, si.chains, sched, fifo=fifo)
        if first is None:
            first = (sched, r)
            out["first_valid_referee"] = r.ok
            out["worst_ratio"] = r.worst_ratio
            out["max_da"] = dict(r.max_da)
            out["time"] = now
            if r.ok:
                out.update(ok=True, sched=sched)
            else:
                out["reason"] = "first valid SA solution fails the referee: " + r.reasons[0]
        if r.ok:
            out["referee_pass"] += 1
            if not out["ok_any"]:
                out["ok_any"] = True
                out["t_first_ok"] = time.perf_counter() - tstart
                out["sched_any"] = sched

    if cur_chi:
        consider(cur_chi, cur_sched, cur_cost)
    while time.perf_counter() - tstart < budget:
        if out["ok_any"]:
            break
        out["iterations"] += 1
        off_task, off_flow, dl = sol
        off_task, off_flow, dl = dict(off_task), dict(off_flow), dict(dl)
        u = rng.random()
        if u < 0.7 or not tasks:
            # AdjustOffset: a random task or flow
            if flows and rng.random() < len(flows) / (len(flows) + len(tasks)):
                f = rng.choice(flows)
                T = inst.tasks[f.src].T
                off_flow[f.name] = rng.randrange(0, T) if rng.random() < 0.5 else \
                    min(T - 1, max(0, off_flow[f.name] + rng.randint(-T // 4, T // 4)))
            else:
                t = rng.choice(tasks)
                ub = t.T - t.C
                off_task[t.name] = rng.randint(0, ub) if rng.random() < 0.5 else \
                    min(ub, max(0, off_task[t.name] + rng.randint(-t.T // 4, t.T // 4)))
        else:
            # AdjustDeadline: a random task's local deadline for EDF
            t = rng.choice(tasks)
            dl[t.name] = rng.randint(t.C, t.T)
        cand = (off_task, off_flow, dl)
        c2, chi2, sched2, _ = m.evaluate(cand)
        if chi2:
            consider(chi2, sched2, c2)
        delta = c2 - cur_cost
        if delta <= 0 or rng.random() < math.exp(-delta / temp):
            sol, cur_cost = cand, c2
            if c2 < best[0]:
                best = (c2, cand)
        temp *= cooling
        if temp < t_min:
            temp = t0
            sol, cur_cost = best[1], best[0]
    out["best_cost"] = best[0]
    if first is None:
        out["reason"] = "SA found no solution satisfying its constraints within the budget (best cost %.0f)" % best[0]
        out["time"] = time.perf_counter() - tstart
    out["total_time"] = time.perf_counter() - tstart
    return out


if __name__ == "__main__":
    import sys
    from common import draw_instance
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    for seed in range(n):
        si = draw_instance(random.Random(seed), n_tasks=10, n_es=3, n_sw=4, n_chains=3, alpha=1.5, seed=seed)
        for strict in (True, False):
            r = run_mclean(si, budget=30, strict=strict)
            print(seed, {k: v for k, v in r.items() if k not in ("sched", "sched_any", "max_da")})
