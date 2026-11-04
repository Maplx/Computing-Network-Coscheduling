"""Baseline: Verucchi, Theile, Caccamo, Bertogna, "Latency-Aware Generation of Single-Rate DAGs from Multi-Rate
Task Sets" (RTAS 2020), extended to the network by the user's rule "every network hop is a computing job".

Network extension.  For a flow f: A -> B over links l1..ln the tasks f@l1 .. f@ln (period T_A, WCET = per-hop
length) are added with the fixed same-period precedences A -> f@l1 -> ... -> f@ln (job k carries A_k's frame; the
paper's PrecedenceEdge), and the multi-rate data edge f@ln -> B keeps Verucchi's job-arrangement enumeration.
Chains are expanded accordingly (A, f@l1, .., f@ln, B, ..).

Method (as published, on our validated reproduction `multirate_dag` / `multirate_dag_graph`): every combination of
per-edge homogeneous arrangements (pre, post, psi) is a candidate single-rate DAG; a candidate is pruned when it
is cyclic, its longest WCET path exceeds the hyperperiod, a chain's data age (Alg. 1, eq. 36: LFT of the last
reaction - EST of the start job) exceeds its bound, or Algorithm 2 (list scheduling in LFT order) fails; among
the survivors the one with the smallest weighted latency is selected.  Two deviations, both forced by the
setting: (1) Algorithm 2 is global list scheduling on identical cores; here the mapping is given, so a ready job
runs on ITS OWN resource (its core, or its link) when that resource is free -- the ready list is still ordered by
LFT; (2) the candidate space is astronomically large for our instances (10^6..10^20), so when it exceeds
EXHAUSTIVE_CAP the candidates are drawn uniformly at random (seeded) until the time budget is spent instead of
enumerated (the paper enumerates everything).

Verdict.  Verucchi's selected schedule is handed to the referee as is (his schedule is a plain-network schedule:
one slot per hop, no queues).  `ok` = that schedule passes the TSN referee; `ok_any` = at least one candidate
that passed his checks passes the referee (the most generous reading); `selected_plain_ok` = the selected
schedule is valid on a plain (non-FIFO) network, i.e. his own setting.
"""
from __future__ import annotations
import heapq
import random
import time
from itertools import product

import common  # noqa: F401
from common import job, hop
from multirate_dag.models import MultiRateTask, DataEdge, PrecedenceEdge, TaskChain, hyperperiod
from multirate_dag.generation import _build_base, _edge_choices_for_data_edge, _precedence_edges, _clone_nodes
from multirate_dag.latency import data_age
from multirate_dag_graph.graph_dag import GraphDAG
from verifier import verify_schedule

_EPS = 1e-9
EXHAUSTIVE_CAP = 20000


def build_model(si):
    inst = si.inst
    tasks, data_edges, prec, resource = [], [], [], {}
    for t in inst.tasks.values():
        tasks.append(MultiRateTask(t.name, float(t.C), float(t.C), float(t.T)))
        resource[t.name] = t.cu
    for f in inst.flows.values():
        T = float(inst.tasks[f.src].T)
        prev = f.src
        for l in f.route:
            n = f"{f.name}@{l}"
            tasks.append(MultiRateTask(n, float(f.length), float(f.length), T))
            resource[n] = l
            prec.append(PrecedenceEdge(prev, n))
            prev = n
        data_edges.append(DataEdge(prev, f.dst))
    for e, (a, b) in inst.locals.items():
        data_edges.append(DataEdge(a, b))
    chains = []
    for name, ctasks, edges, L in si.chains:
        seq = [ctasks[0]]
        for e, b in zip(edges, ctasks[1:]):
            if e in inst.flows:
                seq += [f"{e}@{l}" for l in inst.flows[e].route]
            seq.append(b)
        chains.append(TaskChain(name, tuple(seq), max_age=float(L)))
    return tasks, data_edges, prec, chains, resource


def list_schedule(dag, resource_of):
    """Verucchi's Algorithm 2 with a given mapping (event-driven, same decisions as the time-stepped loop):
    a job is ready when its EST is reached and all its predecessors have finished; a free resource takes the
    ready job with the smallest LFT; a job whose finish would exceed its LFT makes the DAG not schedulable."""
    dag.compute_timing()
    jobs = dag.job_nodes()
    est = {n.node_id: n.est for n in jobs}
    lft = {n.node_id: n.lft for n in jobs}
    wc = {n.node_id: n.wcet for n in jobs}
    res = {n.node_id: resource_of[n.task] for n in jobs}
    preds = {n.node_id: [p for p in dag.predecessors(n.node_id) if dag.node(p).is_job] for n in jobs}
    succs = {n.node_id: [s for s in dag.successors(n.node_id) if dag.node(s).is_job] for n in jobs}
    npred = {j: len(preds[j]) for j in est}
    ready_at = {j: est[j] for j in est}
    events = [(est[j], 0, j) for j in est if npred[j] == 0]
    heapq.heapify(events)
    waiting = {}                            # resource -> heap of (lft, est, job)
    free_at = {}
    placement = {}

    def dispatch(r, t):
        h = waiting.get(r)
        if not h or free_at.get(r, 0.0) > t + _EPS:
            return True
        _, _, j = heapq.heappop(h)
        end = t + wc[j]
        if end > lft[j] + _EPS:
            return False
        placement[j] = (t, end, r)
        free_at[r] = end
        heapq.heappush(events, (end, 1, r))
        for s in succs[j]:
            npred[s] -= 1
            if end > ready_at[s]:
                ready_at[s] = end
            if npred[s] == 0:
                heapq.heappush(events, (ready_at[s], 0, s))
        return True

    while events:
        t, kind, x = heapq.heappop(events)
        if kind == 0:
            r = res[x]
            heapq.heappush(waiting.setdefault(r, []), (lft[x], est[x], x))
        else:
            r = x
        if not dispatch(r, t):
            return None, "a job misses its LFT"
    if len(placement) != len(jobs):
        return None, "deadlock"
    return placement, ""


def to_schedule(placement):
    sched = {}
    for jid, (s, e, r) in placement.items():
        task, k = jid.rsplit(",", 1)
        k = int(k)
        if "@" in task:
            f, l = task.split("@")
            sched[hop(f, k, l)] = int(round(s))
        else:
            sched[job(task, k)] = int(round(s))
    return sched


def _candidates(choices, total, rng):
    """exhaustive enumeration when the space is small, uniform random draws otherwise (endless)."""
    if total <= EXHAUSTIVE_CAP:
        yield from product(*choices)
        return
    while True:
        yield tuple(rng.choice(c) for c in choices)


def run_verucchi(si, budget=60.0, fifo=True, seed=0, referee_all=False):
    inst = si.inst
    t0 = time.perf_counter()
    out = {"method": "verucchi", "ok": False, "ok_any": False, "reason": "", "time": 0.0,
           "candidates_total": None, "candidates_seen": 0, "acyclic": 0, "meet_bounds": 0, "schedulable": 0,
           "referee_checked": 0, "referee_pass": 0, "plain_pass": 0, "exhaustive": None,
           "t_first_valid": None, "t_first_ok": None}
    tasks, data_edges, prec, chains, resource = build_model(si)
    hp = hyperperiod(tasks)
    tasks_by_name = {t.name: t for t in tasks}
    base_nodes, base_edges, jobs_by_task = _build_base(tasks, hp)
    fixed = list(base_edges)
    for pc in prec:
        fixed.extend(_precedence_edges(pc, tasks_by_name, jobs_by_task))
    choices = [_edge_choices_for_data_edge(e, tasks_by_name, jobs_by_task) for e in data_edges]
    total = 1
    for c in choices:
        total *= max(1, len(c))
    out["candidates_total"] = total
    out["exhaustive"] = total <= EXHAUSTIVE_CAP
    out["n_jobs"] = sum(1 for n in base_nodes if n.is_job)
    rng = random.Random(seed)
    best = None                     # (cost, sched, latencies)
    first_pass = None
    timed_out = False
    for combo in _candidates(choices, total, rng):
        if time.perf_counter() - t0 > budget:
            timed_out = True
            break
        out["candidates_seen"] += 1
        nodes = _clone_nodes(base_nodes)
        dag = GraphDAG(nodes, hp)
        for s, d in fixed:
            dag.add_edge(s, d)
        for elist in combo:
            for s, d in elist:
                dag.add_edge(s, d)
        if dag.has_cycle():
            continue
        out["acyclic"] += 1
        if dag.longest_path_wcet() > hp + _EPS:
            continue
        dag.compute_timing()
        try:
            lat = {c.name: data_age(dag, c) for c in chains}
        except RuntimeError:
            continue
        if any(lat[c.name] > c.max_age + _EPS for c in chains):
            continue
        out["meet_bounds"] += 1
        placement, why = list_schedule(dag, resource)
        if placement is None:
            continue
        out["schedulable"] += 1
        if out["t_first_valid"] is None:
            out["t_first_valid"] = time.perf_counter() - t0
        cost = sum(lat[c.name] for c in chains)
        sched = to_schedule(placement)
        if best is None or cost < best[0]:
            best = (cost, sched, lat)
        if first_pass is None or referee_all:
            out["referee_checked"] += 1
            r = verify_schedule(inst, si.chains, sched, fifo=fifo)
            if r.ok:
                out["referee_pass"] += 1
                if first_pass is None:
                    first_pass = (sched, r)
                    out["t_first_ok"] = time.perf_counter() - t0
            if verify_schedule(inst, si.chains, sched, fifo=False).ok:
                out["plain_pass"] += 1
    out["timed_out"] = timed_out
    if best is None:
        out["reason"] = ("no schedulable in-bound candidate among %d seen (budget %gs)" % (out["candidates_seen"], budget)) \
            if timed_out else "no candidate DAG is schedulable and meets the bounds (Verucchi's analysis)"
        out["time"] = time.perf_counter() - t0
        return out
    cost, sched, lat = best
    r = verify_schedule(inst, si.chains, sched, fifo=fifo)
    out["selected_plain_ok"] = verify_schedule(inst, si.chains, sched, fifo=False).ok
    out["worst_ratio"] = r.worst_ratio
    out["max_da"] = dict(r.max_da)
    out["verucchi_age"] = lat
    if r.ok:
        out.update(ok=True, ok_any=True, sched=sched)
    else:
        out["reason"] = "selected DAG's list schedule fails the referee: " + r.reasons[0]
        if first_pass is not None:
            out["ok_any"] = True
            out["sched_any"] = first_pass[0]
    out["time"] = time.perf_counter() - t0
    return out


if __name__ == "__main__":
    import sys
    from common import draw_instance
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    for seed in range(n):
        si = draw_instance(random.Random(seed), n_tasks=10, n_es=3, n_sw=4, n_chains=3, alpha=1.5, seed=seed)
        r = run_verucchi(si, budget=60)
        print(seed, {k: v for k, v in r.items() if k not in ("sched", "sched_any", "max_da", "verucchi_age")})
