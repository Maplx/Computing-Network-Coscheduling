"""RQ1 (alpha-free version): per-gjld EXACT optimum vs the analytic bounds.

For every gjld g of small chains (one-shot candidate space = the repo's):
  DAmin(g)      exact smallest achievable max DA of g   (CP-SAT, sigma fixed,
                objective min_maxda), in three worlds:
                  ncnn : no CU contention, network ignored   (the analytic world)
                  nn   : CU contention, network ignored
                  full : CU contention + fixed-GCL network
                (None = no deadline-feasible schedule at all)
  LB_all(g)     enhanced-ladder lower-bound term  sum_seg v + max_seg d
                (pivot = ANY segment -- what count_singlechain / gjld_impossible use)
  LB_last(g)    same with the pivot restricted to the LAST segment (sound by
                construction: every sink chain is realized)
  UB(g)         enhanced-ladder upper-bound term sum_seg u
Soundness of an LB: LB(g) <= DAmin_ncnn(g) for every g with a schedule.
Also reported: dead pairs vs (DAmin_ncnn is None), the GCL solo test vs
(DAmin_full is None), and how far UB sits above DAmin (certificate slack).
-> figures/exp_groundtruth2_<wmode>.json"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import itertools
import json
import random
import time
from dataclasses import replace

from ejld_core import EJLD, EPS, build_ejld_set, count_ejlds
from ejld_pair import pair_chain_bounds, pair_feasible
from gcl_net import arrival
from cosynth import Model, Options, draw_chain_instance, verify

POOL = [10, 20, 30]
NS = [3, 4]
REPS = int(_sys.argv[1]) if len(_sys.argv) > 1 else 8
WMODE = _sys.argv[2] if len(_sys.argv) > 2 else "w1"
RAW_CAP = 1200
SEED = 21
OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def analytic_terms(inst, reads):
    """-> (dead, LB_all, LB_last, UB)."""
    ne = len(inst.edges)
    ejlds = [EJLD(inst.data_edge(e), tuple(reads[e])) for e in range(ne)]
    segs, k = [], 0
    while k < ne:
        if k + 1 < ne:
            p1, p2 = ejlds[k], ejlds[k + 1]
            if not pair_feasible(p1, p2):
                return True, None, None, None
            rows = pair_chain_bounds(p1, p2)
            maxlb = max(lb for lb, _ in rows)
            minlb = min(lb for lb, _ in rows)
            ub = max(u for _, u in rows)
            jlb, jub = (0.0, 0.0) if k + 2 >= ne else p2.junc_span
            segs.append((minlb - jub, maxlb - minlb, ub - jlb))
            k += 2
        else:
            p = ejlds[k]
            segs.append((p.da_min_lb, p.da_max_lb - p.da_min_lb, p.da_max_ub))
            k += 1
    sv = sum(v for v, _, _ in segs)
    lb_all = sv + max(d for _, d, _ in segs)
    lb_last = sv + segs[-1][1]
    ub = sum(u for _, _, u in segs)
    return False, lb_all, lb_last, ub


def gcl_pruned(inst, reads):
    for e, (p, c) in enumerate(inst.edges):
        route = inst.route(e)
        if not route:
            continue
        for l, i in enumerate(reads[e]):
            if arrival(inst.ports, route, inst.queue[e], inst.TG, inst.OPEN,
                       i * inst.per[p] + inst.wc[p]) > (l + 1) * inst.per[c] - inst.wc[c]:
                return True
    return False


def damin(inst, reads, contention=True, ignore_net=False):
    inst2 = inst if contention else replace(inst, cu=tuple(f"own{t}" for t in range(len(inst.per))))
    opts = Options(comm="buffered", wrap_reads=False, da_bounds=False, objective="min_maxda",
                   ignore_net=ignore_net)
    name, dt, sol = Model(inst2, opts, sigma_fixed=reads).solve(time_limit=30, workers=3)
    if sol is None:
        assert name == "INFEASIBLE", name
        return None
    assert not verify(inst2, sol, opts)
    assert name == "OPTIMAL", name
    return sol.objective


def main():
    rng = random.Random(SEED)
    results = []
    for n in NS:
        done = 0
        while done < REPS:
            per = [rng.choice(POOL) for _ in range(n)]
            wc = [1] * n if WMODE == "w1" else [max(1, T // 4) for T in per]
            inst = draw_chain_instance(per, rng, wc=wc)
            sets = [build_ejld_set(inst.data_edge(e), cap=RAW_CAP) if
                    count_ejlds(inst.data_edge(e)) <= RAW_CAP else None
                    for e in range(n - 1)]
            if any(s is None for s in sets):
                continue
            raw = 1
            for s in sets:
                raw *= len(s)
            if raw > RAW_CAP:
                continue
            t0 = time.perf_counter()
            per_g = []
            for combo in itertools.product(*sets):
                reads = [list(p.reads) for p in combo]
                dead, lb_all, lb_last, ub = analytic_terms(inst, reads)
                g = gcl_pruned(inst, reads)
                d_ncnn = damin(inst, reads, contention=False, ignore_net=True)
                d_nn = damin(inst, reads, contention=True, ignore_net=True)
                d_full = damin(inst, reads, contention=True, ignore_net=False)
                per_g.append(dict(reads=reads, dead=dead, lb_all=lb_all, lb_last=lb_last,
                                  ub=ub, gcl=g, d_ncnn=d_ncnn, d_nn=d_nn, d_full=d_full))
            # tallies
            t = dict(raw=raw, dead=0, dead_ok=0, sched_ncnn=0, sched_full=0, gcl=0,
                     gcl_ok=0, unsound_all=0, unsound_last=0, ub_ok=0,
                     gap_lb_last=[], gap_lb_all=[], gap_ub=[], net_cost=[], cu_cost=[])
            for x in per_g:
                t["dead"] += x["dead"]
                if x["dead"]:
                    t["dead_ok"] += x["d_ncnn"] is None
                t["sched_ncnn"] += x["d_ncnn"] is not None
                t["sched_full"] += x["d_full"] is not None
                t["gcl"] += x["gcl"]
                if x["gcl"]:
                    t["gcl_ok"] += x["d_full"] is None
                if x["d_ncnn"] is not None and not x["dead"]:
                    t["unsound_all"] += x["lb_all"] > x["d_ncnn"] + EPS
                    t["unsound_last"] += x["lb_last"] > x["d_ncnn"] + EPS
                    t["gap_lb_last"].append(x["d_ncnn"] - x["lb_last"])
                    t["gap_lb_all"].append(x["d_ncnn"] - x["lb_all"])
                    t["gap_ub"].append(x["ub"] - x["d_ncnn"])
                    t["ub_ok"] += x["ub"] >= x["d_ncnn"] - EPS
                if x["d_nn"] is not None and x["d_ncnn"] is not None:
                    t["cu_cost"].append(x["d_nn"] - x["d_ncnn"])
                if x["d_full"] is not None and x["d_nn"] is not None:
                    t["net_cost"].append(x["d_full"] - x["d_nn"])
            mean = lambda xs: (sum(xs) / len(xs)) if xs else None
            row = dict(n=n, per=per, wc=wc, hp=inst.hp, base=sum(set(per)), ecu=inst.ecu,
                       remote=inst.n_remote(), secs=time.perf_counter() - t0,
                       **{k: (v if not isinstance(v, list) else None) for k, v in t.items()},
                       mean_gap_lb_last=mean(t["gap_lb_last"]), mean_gap_lb_all=mean(t["gap_lb_all"]),
                       mean_gap_ub=mean(t["gap_ub"]), mean_cu_cost=mean(t["cu_cost"]),
                       mean_net_cost=mean(t["net_cost"]),
                       max_net_cost=(max(t["net_cost"]) if t["net_cost"] else None),
                       best_ncnn=min((x["d_ncnn"] for x in per_g if x["d_ncnn"] is not None), default=None),
                       best_full=min((x["d_full"] for x in per_g if x["d_full"] is not None), default=None),
                       best_lb_all=min((x["lb_all"] for x in per_g if not x["dead"]), default=None),
                       best_lb_last=min((x["lb_last"] for x in per_g if not x["dead"]), default=None),
                       best_ub=min((x["ub"] for x in per_g if not x["dead"]), default=None))
            results.append(row)
            print(f"N={n} per={per} ecu={inst.ecu} rem={row['remote']}: raw={raw} dead={t['dead']} "
                  f"(all unschedulable: {t['dead_ok']}) sched ncnn={t['sched_ncnn']} full={t['sched_full']} "
                  f"gcl={t['gcl']} (ok {t['gcl_ok']}) | UNSOUND lb_all={t['unsound_all']} "
                  f"lb_last={t['unsound_last']} | gap lb_last={row['mean_gap_lb_last']} "
                  f"lb_all={row['mean_gap_lb_all']} ub={row['mean_gap_ub']} | cu_cost={row['mean_cu_cost']} "
                  f"net_cost={row['mean_net_cost']} (max {row['max_net_cost']}) | best DA ncnn={row['best_ncnn']} "
                  f"full={row['best_full']} lb_all={row['best_lb_all']} lb_last={row['best_lb_last']} "
                  f"ub={row['best_ub']} ({row['secs']:.0f}s)", flush=True)
            done += 1
            (OUT / f"exp_groundtruth2_{WMODE}.json").write_text(json.dumps(results, indent=1))
    print("done")


if __name__ == "__main__":
    main()
