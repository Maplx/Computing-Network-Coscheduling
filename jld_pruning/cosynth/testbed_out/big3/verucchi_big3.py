#!/usr/bin/env python3
"""verucchi_big3.py  --  Verucchi et al. (RTAS 2020) as the baseline on the BIG3 testbed instance (10-30).

    python verucchi_big3.py <variant A|B> [budget_s] [workers]

Builds the big3iw6 instance (BIG3_GROUPED, same WCETs / L / platform knobs as the deployed big3iw6), runs Verucchi's
method on it with the user's rule "every network hop is a computing job" (as in sim/method_verucchi.py), selects his
schedule, and writes tb_big3_verucchi_<variant>.json in the format tb3.py make expects.  Then a testbed-model referee
(the constraints our CP-SAT schedule honours: window, CU/link exclusivity, same-queue FIFO order, data visibility with
DDS + guard) says whether his schedule can work on the testbed, and testbed_pipeline.measured_reads_and_da predicts the
chain data ages the testbed will measure.

Variants
  A  as published: a frame is visible to the consumer the instant its last hop ends; no DDS send cost, no serialisation
     delay of big samples, no receive guard, no inter-process delay on local edges.
  B  Verucchi given the SAME platform constants as our method: fixed-precedence pseudo jobs  src -> tx (DDS_TX + tx_x)
     -> hops -> rx (DDS_RX + GUARD + g_x) -> [data edge] -> dst,  and  src -> guard (2 ms) -> [data edge] -> dst  on the
     local edges >= 100 KB.  (pseudo jobs run on private resources.)

Both variants: multi-fragment flows are pipelined (the switches forward fragment by fragment): the first-link hop job
lasts the whole train, each further hop job the per-fragment forwarding delay (Flow.hop, 12 us), as in our table; a
single-frame flow is store-and-forward (every hop lasts the frame).  Compute jobs start on the ms grid (tt_load tables).
The candidate space (3^28 * 6^5 ~ 1e17 arrangement combinations) is sampled uniformly at random within the budget
(the paper enumerates; identical deviation as in the simulation).  Selection = min sum of chain data ages among the
candidates that are acyclic, fit the hyperperiod, meet every bound by his analysis (Alg. 1) and are schedulable by
Alg. 2; if no candidate meets the bounds, the best schedulable one is written as a FALLBACK and flagged.
"""
import heapq, json, math, os, random, sys, time
from itertools import product

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(OUT)))
for p in (OUT, os.path.dirname(OUT), ROOT):
    sys.path.insert(0, p)

# the deployed big3iw6 knobs (BIG3_PLAN.md section 8, iw3..iw6)
os.environ.setdefault("BIG3_GROUPED", "1")
os.environ.setdefault("BIG3_MARGIN_MS", "200")
os.environ.setdefault("BIG3_LOCAL_GUARD_KB", "100")
os.environ.setdefault("BIG3_TX_US_PER_MB", "4600")
os.environ.setdefault("BIG3_GUARD_US_PER_MB", "4000")

import testbed_pipeline as tp                                     # noqa: E402
from tsn_merge import job, hop                                     # noqa: E402
import big3_instance as bi                                         # noqa: E402
from multirate_dag.models import MultiRateTask, DataEdge, PrecedenceEdge, TaskChain, hyperperiod   # noqa: E402
from multirate_dag.generation import _build_base, _edge_choices_for_data_edge, _precedence_edges, _clone_nodes  # noqa: E402
from multirate_dag.latency import data_age                         # noqa: E402
from multirate_dag_graph.graph_dag import GraphDAG                 # noqa: E402

MS = 1000
_EPS = 1e-9


def platform():
    """the big3iw6 instance with the platform constants big3_instance.main() sets."""
    tp.DDS_TX, tp.DDS_RX, tp.GUARD = 300, 25, int(os.environ.get("BIG3_GUARD", 1000))
    inst, chains, nbytes = bi.build(3.0)
    tp.UNSHAPED_SRC = set()
    size = {(a, b): sz for a, b, sz in bi.EDGES}
    gmin = int(os.environ["BIG3_LOCAL_GUARD_KB"]) * 1000
    tp.LOCAL_GUARD = {e: 2000 for e, (a, b) in inst.locals.items() if size.get((a, b), 0) >= gmin}
    txmb, gmb = int(os.environ["BIG3_TX_US_PER_MB"]), int(os.environ["BIG3_GUARD_US_PER_MB"])
    tp.FLOW_EXTRA = {f: (nbytes[f] * txmb // 1_000_000, nbytes[f] * gmb // 1_000_000) for f in inst.flows if nbytes[f] >= 100_000}
    return inst, chains, nbytes


# --------------------------------------------------------------------------------------------------
# Verucchi model of the instance
# --------------------------------------------------------------------------------------------------
def build_model(inst, chains, variant):
    tasks, data_edges, prec, resource = [], [], [], {}
    for t in inst.tasks.values():
        tasks.append(MultiRateTask(t.name, float(t.C), float(t.C), float(t.T)))
        resource[t.name] = t.cu
    seg = {}                       # edge name -> list of task names between producer and consumer (precedence chain)
    for f in inst.flows.values():
        T = float(inst.tasks[f.src].T)
        names = []
        if variant == "B":
            tx = f"{f.name}|tx"
            tasks.append(MultiRateTask(tx, float(tp.DDS_TX + tp.FLOW_EXTRA.get(f.name, (0, 0))[0]), 0.0, T))
            resource[tx] = "tx:" + f.name
            names.append(tx)
        for i, l in enumerate(f.route):
            n = f"{f.name}@{l}"
            dur = float(f.length) if (i == 0 or not f.hop) else float(f.hop)
            tasks.append(MultiRateTask(n, dur, dur, T))
            resource[n] = l
            names.append(n)
        if f.hop and len(f.route) > 1:
            # pipelined train: the hop jobs after the first one last only the forwarding delay (the train is still
            # flowing); the data is complete at the consumer's host only when the whole train has passed the last link
            arr = f"{f.name}|arr"
            tasks.append(MultiRateTask(arr, float(f.length - f.hop), 0.0, T))
            resource[arr] = "arr:" + f.name
            names.append(arr)
        if variant == "B":
            rx = f"{f.name}|rx"
            tasks.append(MultiRateTask(rx, float(tp.DDS_RX + tp.GUARD + tp.FLOW_EXTRA.get(f.name, (0, 0))[1]), 0.0, T))
            resource[rx] = "rx:" + f.name
            names.append(rx)
        prev = f.src
        for n in names:
            prec.append(PrecedenceEdge(prev, n))
            prev = n
        data_edges.append(DataEdge(prev, f.dst))
        seg[f.name] = names
    for e, (a, b) in inst.locals.items():
        names = []
        if variant == "B" and e in tp.LOCAL_GUARD:
            g = f"{e}|g"
            tasks.append(MultiRateTask(g, float(tp.LOCAL_GUARD[e]), 0.0, float(inst.tasks[a].T)))
            resource[g] = "g:" + e
            prec.append(PrecedenceEdge(a, g))
            names.append(g)
        data_edges.append(DataEdge(names[-1] if names else a, b))
        seg[e] = names
    vchains = []
    for name, ctasks, edges, L in chains:
        sq = [ctasks[0]]
        for e, b in zip(edges, ctasks[1:]):
            sq += seg[e] + [b]
        vchains.append(TaskChain(name, tuple(sq), max_age=float(L)))
    return tasks, data_edges, prec, vchains, resource, seg


def list_schedule(dag, resource_of, ms_grid_tasks):
    """Verucchi's Algorithm 2 with the given mapping (sim/method_verucchi.list_schedule) + compute jobs on the ms grid."""
    dag.compute_timing()
    jobs = dag.job_nodes()
    est = {n.node_id: n.est for n in jobs}
    lft = {n.node_id: n.lft for n in jobs}
    wc = {n.node_id: n.wcet for n in jobs}
    res = {n.node_id: resource_of[n.task] for n in jobs}
    grid = {n.node_id: n.task in ms_grid_tasks for n in jobs}
    preds = {n.node_id: [p for p in dag.predecessors(n.node_id) if dag.node(p).is_job] for n in jobs}
    succs = {n.node_id: [s for s in dag.successors(n.node_id) if dag.node(s).is_job] for n in jobs}
    npred = {j: len(preds[j]) for j in est}
    ready_at = {j: est[j] for j in est}
    events = [(est[j], 0, j) for j in est if npred[j] == 0]
    heapq.heapify(events)
    waiting, free_at, placement = {}, {}, {}

    def dispatch(r, t):
        h = waiting.get(r)
        if not h or free_at.get(r, 0.0) > t + _EPS:
            return True
        _, _, j = heapq.heappop(h)
        if grid[j]:
            t = math.ceil(t / MS - _EPS) * MS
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
            return None
    if len(placement) != len(jobs):
        return None
    return placement


def to_schedule(placement, inst):
    sched = {}
    for jid, (s, e, r) in placement.items():
        task, k = jid.rsplit(",", 1)
        k = int(k)
        if "|" in task:
            continue                       # pseudo job (tx / rx / guard)
        if "@" in task:
            f, l = task.split("@")
            sched[hop(f, k, l)] = int(round(s))
        else:
            sched[job(task, k)] = int(round(s))
    return sched


def assumed_reads(combo, data_edges, seg_tail, inst):
    """JLDs Verucchi's DAG asserts: for every data edge and consumer job l, the largest producer index k with a
    'pre' edge (producer side job k -> consumer job l).  Returns [(edge, k, l)]."""
    out = []
    for e, elist in zip(data_edges, combo):
        ename = seg_tail[e.producer] if e.producer in seg_tail else None
        if ename is None:                  # local edge without guard: producer is the task itself
            ename = next(n for n, (a, b) in inst.locals.items() if a == e.producer and b == e.consumer)
        best = {}
        for s, d in elist:
            st, sk = s.rsplit(",", 1); dt, dk = d.rsplit(",", 1)
            if st == e.producer and dt == e.consumer:
                best[int(dk)] = max(best.get(int(dk), -1), int(sk))
        for l, k in sorted(best.items()):
            out.append([ename, k, l])
    return out


def worker(args):
    variant, seed, budget = args
    inst, chains, nbytes = platform()
    tasks, data_edges, prec, vchains, resource, seg = build_model(inst, chains, variant)
    hp = hyperperiod(tasks)
    by_name = {t.name: t for t in tasks}
    base_nodes, base_edges, jobs_by_task = _build_base(tasks, hp)
    fixed = list(base_edges)
    for pc in prec:
        fixed.extend(_precedence_edges(pc, by_name, jobs_by_task))
    choices = [_edge_choices_for_data_edge(e, by_name, jobs_by_task) for e in data_edges]
    total = 1
    for c in choices:
        total *= max(1, len(c))
    seg_tail = {}
    for e, names in seg.items():
        if names:
            seg_tail[names[-1]] = e
    ms_grid_tasks = set(inst.tasks)
    rng = random.Random(seed)
    st = {"seen": 0, "acyclic": 0, "fits_hp": 0, "meet_bounds": 0, "schedulable": 0, "sched_meet": 0}
    best_ok = best_any = None
    t0 = time.perf_counter()
    gen = product(*choices) if total <= 20000 else iter(lambda: tuple(rng.choice(c) for c in choices), None)
    for combo in gen:
        if time.perf_counter() - t0 > budget:
            break
        st["seen"] += 1
        nodes = _clone_nodes(base_nodes)
        dag = GraphDAG(nodes, hp)
        for s, d in fixed:
            dag.add_edge(s, d)
        for elist in combo:
            for s, d in elist:
                dag.add_edge(s, d)
        if dag.has_cycle():
            continue
        st["acyclic"] += 1
        if dag.longest_path_wcet() > hp + _EPS:
            continue
        st["fits_hp"] += 1
        dag.compute_timing()
        try:
            lat = {c.name: data_age(dag, c) for c in vchains}
        except RuntimeError:
            continue
        meets = all(lat[c.name] <= c.max_age + _EPS for c in vchains)
        st["meet_bounds"] += meets
        placement = list_schedule(dag, resource, ms_grid_tasks)
        if placement is None:
            continue
        st["schedulable"] += 1
        st["sched_meet"] += meets
        cost = sum(lat.values())
        rec = (cost, to_schedule(placement, inst), lat, assumed_reads(combo, data_edges, seg_tail, inst), meets)
        if best_any is None or cost < best_any[0]:
            best_any = rec
        if meets and (best_ok is None or cost < best_ok[0]):
            best_ok = rec
    st["total"] = total
    st["time"] = time.perf_counter() - t0
    return st, best_ok, best_any


# --------------------------------------------------------------------------------------------------
# testbed-model referee
# --------------------------------------------------------------------------------------------------
def referee(inst, sched, jlds):
    errs = list(tp.verify(inst, jlds, sched))         # S1 window, S2 exclusivity on CUs and links, JLD with DDS_RX only
    # frames confined to the producer's period window; pipelining order; visibility with GUARD + g_x (what the testbed needs)
    for f in inst.flows.values():
        for k in range(inst.nf(f.name)):
            T = inst.tasks[f.src].T
            s0 = sched[hop(f.name, k, f.route[0])]
            if s0 < sched[job(f.src, k)] + inst.tasks[f.src].C:
                errs.append(f"T1 {f.name}.{k} first hop {s0} before the producer finishes")
            if s0 < sched[job(f.src, k)] + inst.tasks[f.src].C + tp.DDS_TX + tp.FLOW_EXTRA.get(f.name, (0, 0))[0]:
                errs.append(f"T2 {f.name}.{k} first hop {s0}: the host cannot have handed the frame over yet "
                            f"(finish + DDS_TX + serialisation = {sched[job(f.src, k)] + inst.tasks[f.src].C + tp.DDS_TX + tp.FLOW_EXTRA.get(f.name, (0, 0))[0]})")
            for i in range(1, len(f.route)):
                a, b = sched[hop(f.name, k, f.route[i - 1])], sched[hop(f.name, k, f.route[i])]
                if b < a + (f.hop or f.length):
                    errs.append(f"T3 {f.name}.{k} hop {f.route[i]} at {b} before forwarding from {f.route[i-1]} ({a})")
            end = sched[hop(f.name, k, f.route[-1])] + f.length
            if end > (k + 1) * T:
                errs.append(f"T4 {f.name}.{k} arrives {end} after the producer's period window {(k + 1) * T}")
    for e, k, l in jlds:
        if e in inst.flows:
            f = inst.flows[e]
            need = sched[hop(e, k, f.route[-1])] + f.length + tp.DDS_RX + tp.GUARD + tp.FLOW_EXTRA.get(e, (0, 0))[1]
            if sched[job(f.dst, l)] < need:
                errs.append(f"T5 {e}({k}->{l}) consumer starts {sched[job(f.dst, l)]} < visible {need} (arrival + DDS_RX + GUARD + guard_x)")
        else:
            a, b = inst.locals[e]
            need = sched[job(a, k)] + inst.tasks[a].C + tp.LOCAL_GUARD.get(e, 0)
            if sched[job(b, l)] < need:
                errs.append(f"T5 {e}({k}->{l}) consumer starts {sched[job(b, l)]} < visible {need} (producer end + local guard)")
    # same-queue FIFO: two frames of different flows sharing links in one class keep one order on every shared link
    fl = list(inst.flows.values())
    for i in range(len(fl)):
        for j in range(i + 1, len(fl)):
            f, g = fl[i], fl[j]
            if f.queue != g.queue:
                continue
            shared = [l for l in f.route if l in g.route]
            if not shared:
                continue
            for kf in range(inst.nf(f.name)):
                for kg in range(inst.nf(g.name)):
                    order = set()
                    for l in shared:
                        a, b = sched[hop(f.name, kf, l)], sched[hop(g.name, kg, l)]
                        order.add(a < b)
                    if len(order) > 1:
                        errs.append(f"T6 FIFO order of {f.name}.{kf} / {g.name}.{kg} differs between shared links {shared}")
    return errs


def predict_da(inst, chains, sched, full):
    """max data age per chain for the reads the schedule induces.  full=False: visibility = arrival + DDS_RX (the model's
    own prediction, testbed_pipeline.measured_reads_and_da); full=True: + GUARD + guard_x on flows and the local guard on
    local edges, i.e. a read with less slack than that is counted as reading the PREVIOUS sample (what the testbed does
    to a consumer that starts before its data has been received)."""
    def avail(e, k):
        if e in inst.flows:
            f = inst.flows[e]
            x = tp.DDS_RX + (tp.GUARD + tp.FLOW_EXTRA.get(e, (0, 0))[1] if full else 0)
            return sched[hop(e, k % inst.nf(e), f.route[-1])] + f.length + x + (k // inst.nf(e)) * inst.hp
        src, _ = inst.locals[e]
        return sched[job(src, k % inst.n(src))] + inst.tasks[src].C + (tp.LOCAL_GUARD.get(e, 0) if full else 0) + (k // inst.n(src)) * inst.hp
    worst = {}
    for name, tasks, edges, L in chains:
        for l in range(inst.n(tasks[-1])):
            idx, shift = l, 0
            for q in range(len(tasks) - 1, 0, -1):
                e, src = edges[q - 1], tasks[q - 1]
                start = sched[job(tasks[q], idx)] + shift * inst.hp
                lo = (shift - 3) * inst.n(src)
                best = max((kk for kk in range(lo, (shift + 1) * inst.n(src)) if avail(e, kk) <= start), default=lo)
                sh = best // inst.n(src)
                idx, shift = best - sh * inst.n(src), sh
            da = sched[job(tasks[-1], l)] + inst.tasks[tasks[-1]].C - (sched[job(tasks[0], idx)] + shift * inst.hp)
            worst[name] = max(worst.get(name, 0), da)
    return worst


def main():
    variant = sys.argv[1].upper()
    budget = float(sys.argv[2]) if len(sys.argv) > 2 else 600.0
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    assert variant in ("A", "B")
    inst, chains, nbytes = platform()
    print(f"BIG3 (big3iw6 knobs): {len(inst.tasks)} tasks, {len(inst.flows)} flows, {len(inst.locals)} local edges, {len(chains)} chains; "
          f"variant {variant}, budget {budget:.0f} s x {workers} workers", flush=True)
    print("LOCAL_GUARD", sorted(tp.LOCAL_GUARD), "FLOW_EXTRA", tp.FLOW_EXTRA, flush=True)
    import multiprocessing as mp
    with mp.Pool(workers) as pool:
        results = pool.map(worker, [(variant, 1000 + i, budget) for i in range(workers)])
    agg = {}
    for st, _, _ in results:
        for k, v in st.items():
            agg[k] = (agg.get(k, 0) + v) if k != "total" else v
    agg["time"] = max(st["time"] for st, _, _ in results)
    print("Verucchi candidates:", agg, flush=True)
    oks = [r[1] for r in results if r[1] is not None]
    anys = [r[2] for r in results if r[2] is not None]
    best_ok = min(oks, key=lambda r: r[0]) if oks else None
    best_any = min(anys, key=lambda r: r[0]) if anys else None
    if best_any is None:
        print("Verucchi: no candidate is schedulable (Alg. 2) among those seen -> nothing to deploy")
        json.dump({"variant": variant, "stats": agg, "result": "no schedulable candidate"},
                  open(os.path.join(OUT, f"tb_big3_verucchi_{variant}.json"), "w"), indent=1)
        return
    chosen = best_ok if best_ok is not None else best_any
    fallback = best_ok is None
    cost, sched, lat, jlds, meets = chosen
    Ls = {c[0]: c[3] for c in chains}
    print(("SELECTED (meets every bound by Verucchi's analysis)" if not fallback else
           "FALLBACK (no candidate meets the bounds by his analysis; best schedulable one written)"), f"sum of ages {cost / MS:.0f} ms")
    print("Verucchi's data age per chain [ms] (his analysis / L):",
          {k: f"{v / MS:.0f}/{Ls[k] // MS}" + ("" if v <= Ls[k] else " OVER") for k, v in sorted(lat.items())})
    # referee + prediction
    errs = referee(inst, sched, jlds)
    print(f"\nREFEREE (testbed model): {'VALID' if not errs else 'NOT SCHEDULABLE'}  ({len(errs)} violations)")
    kinds = {}
    for e in errs:
        kinds[e.split()[0]] = kinds.get(e.split()[0], 0) + 1
    print("  by rule:", kinds)
    for e in errs[:12]:
        print("   ", e)
    worst = predict_da(inst, chains, sched, full=False)
    over = sorted(k for k, v in worst.items() if v > Ls[k])
    print(f"\nPREDICTED data age, model visibility (arrival + DDS_RX) per chain [ms]:",
          {k: f"{v / MS:.0f}/{Ls[k] // MS}" for k, v in sorted(worst.items())})
    print(f"  chains over L: {len(over)}/{len(chains)}", over)
    worst_full = predict_da(inst, chains, sched, full=True)
    over_full = sorted(k for k, v in worst_full.items() if v > Ls[k])
    print(f"PREDICTED data age, testbed visibility (+ GUARD + guard_x / local guard) per chain [ms]:",
          {k: f"{v / MS:.0f}/{Ls[k] // MS}" for k, v in sorted(worst_full.items())})
    print(f"  chains over L: {len(over_full)}/{len(chains)}", over_full)
    out = {"L": Ls, "alpha": 3.0, "variant": variant, "method": "verucchi", "fallback": fallback,
           "chains": [{"name": c[0], "tasks": c[1], "edges": c[2], "L": c[3]} for c in chains],
           "tasks": {t.name: {"T": t.T, "C": t.C, "cu": t.cu} for t in inst.tasks.values()},
           "flows": {f.name: {"src": f.src, "dst": f.dst, "length": f.length, "route": list(f.route), "queue": f.queue,
                              "bytes": nbytes[f.name]} for f in inst.flows.values()},
           "locals": {e: list(v) for e, v in inst.locals.items()},
           "jlds": jlds, "sched_us": sched, "one_to_one": False, "consistent_reads": False, "wcet_estimated": [],
           "verucchi": {"stats": agg, "age_us": lat, "meets_bounds": meets, "sum_age_us": cost},
           "referee": {"valid": not errs, "violations": errs, "by_rule": kinds},
           "predicted_da_us": {k: v for k, v in worst.items()}, "predicted_over": over,
           "predicted_da_full_us": {k: v for k, v in worst_full.items()}, "predicted_over_full": over_full}
    path = os.path.join(OUT, f"tb_big3_verucchi_{variant}.json")
    json.dump(out, open(path, "w"), indent=1)
    print("written", path)


if __name__ == "__main__":
    main()
