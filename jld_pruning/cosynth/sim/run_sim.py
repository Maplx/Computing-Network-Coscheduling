"""Experiment runner: our method vs the three baselines on random instances, judged by the common referee.

    python run_sim.py --exp alpha|size|load|hops|all [--reps 20] [--budget 60] [--workers 4] [--methods a,b,..]
                      [--out figures/sim] [--alpha 1.0] [--resume]

Every (experiment, x-value, instance, method) run is one record appended to <out>/<exp>.jsonl as soon as it
finishes (restartable with --resume).  Metrics: ok (the method's own output passes the referee), ok_any (some
self-declared solution within the budget passes), time (to the method's own output), t_first_valid / t_first_ok.

Experiments (instance generator `common.draw_instance`, testbed-style: 3 end stations on a line of switches,
3 cores per ES, periods {10, 20, 50, 100} ms, WCET = period * U(1 %, 6 %), measured Autoware message sizes):
  alpha : the same 12-task instances with the chain bounds L = alpha * sum of distinct periods, alpha from loose to tight
  size  : 8 .. 32 tasks (chains = tasks / 3) at a fixed alpha
  load  : message sizes x 1, 3, 6, 10 (network load) at 16 tasks and a fixed alpha
  hops  : 2, 4, 8 switches on the line at 12 tasks and a fixed alpha
"""
from __future__ import annotations
import argparse
import json
import os
import random
import sys
import time
import traceback
from multiprocessing import Pool

import common  # noqa: F401
from common import draw_instance, with_alpha, with_beta

METHODS = ["ours", "ours_table", "ours_nocheck", "becker", "verucchi", "mclean", "mclean_iso", "mclean_lenient", "direct", "direct_first"]
DEFAULTS = dict(n_tasks=12, n_es=3, n_sw=4, cores_per_es=3, n_chains=4, chain_len=(3, 6), alpha=1.0,
                core_util=(0.5, 0.7), link_util=(0.25, 0.35))
EXPS = {
    "alpha": dict(x="alpha", values=[2.0, 1.5, 1.2, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5], base=dict(n_tasks=12, n_chains=4),
                  same_instance=True),
    "size": dict(x="n_tasks", values=[8, 12, 16, 24, 32], base=dict()),
    "load": dict(x="link_util", values=[0.05, 0.2, 0.4, 0.6], base=dict(n_tasks=16, n_chains=5)),
    "hops": dict(x="n_sw", values=[2, 4, 8], base=dict(n_tasks=12, n_chains=4)),
    # sim v2 (10-26): realistic loads, L = beta * chain_lb (common.with_beta), README section 7.  Moderate profile:
    # core 20-40 %, busiest link 10-30 %; the heavy profile (30-60 % / 20-40 %) is solved by almost nobody (calib_v2).
    "beta": dict(x="beta", values=[3.0, 2.0, 1.5, 1.25, 1.0], same_instance=True,
                 base=dict(n_tasks=12, n_chains=4, core_util=(0.2, 0.4), link_util=(0.1, 0.3))),
    "cload": dict(x="core_util", values=[(0.1, 0.2), (0.2, 0.4), (0.4, 0.6)],
                  base=dict(n_tasks=12, n_chains=4, link_util=(0.1, 0.3), beta=2.0)),
    "load2": dict(x="link_util", values=[0.05, 0.2, 0.4, 0.6], base=dict(n_tasks=12, n_chains=4, core_util=(0.2, 0.4), beta=2.0)),
    "dyn": dict(x="beta", values=[2.0], base=dict(n_tasks=12, n_chains=4, core_util=(0.2, 0.4), link_util=(0.1, 0.3)), dyn=True),
    # utilisation sweeps (10-28): the SAME 20 seeds at every point (same task graph, placement, periods, chains);
    # only the WCETs (ucore) or the message sizes (ulink, shrink_to_fit keeps infeasible-by-construction draws
    # instead of redrawing) scale with the target.  beta = 2, four methods.
    "ucore": dict(x="core_util", values=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8], same_instance=True,
                  base=dict(n_tasks=12, n_chains=4, link_util=0.05, beta=2.0)),
    # ulink stops at 0.4: a frame must be deliverable inside its producer's period, which caps the realised
    # busiest-link load at ~0.3-0.4 (checked 10-28: targets 0.5-0.7 shrink back to the same 0.28-0.38).
    "ulink": dict(x="link_util", values=[0.05, 0.1, 0.2, 0.3, 0.4], same_instance=True,
                  base=dict(n_tasks=12, n_chains=4, core_util=0.3, beta=2.0, shrink_to_fit=True)),
    # utilisation sweeps v2 (10-30): L = alpha * sum of distinct periods (--alpha, load-independent), 16 tasks /
    # 6 chains, chain-adjacent tasks placed on different ES (remote_place: ~19 flows per instance), message sizes
    # scaled to the link target with per-flow capping (busiest link reaches ~0.6-0.7 at target 0.8-1.0).
    "ucore2": dict(x="core_util", values=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8], same_instance=True,
                   base=dict(n_tasks=16, n_chains=6, link_util=0.3, shrink_to_fit=True, remote_place=True)),
    "ulink2": dict(x="link_util", values=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0], same_instance=True,
                   base=dict(n_tasks=16, n_chains=6, core_util=0.3, shrink_to_fit=True, remote_place=True)),
}


def inst_stats(si):
    inst = si.inst
    load, cload = {}, {}
    for f in inst.flows.values():
        for l in f.route:
            load[l] = load.get(l, 0) + inst.nf(f.name) * f.length
    for t in inst.tasks.values():
        cload[t.cu] = cload.get(t.cu, 0) + inst.n(t.name) * t.C
    return dict(n_tasks=len(inst.tasks), n_flows=len(inst.flows), n_locals=len(inst.locals), hp=inst.hp,
                n_chains=len(si.chains), chain_len=[len(c[1]) for c in si.chains], L=[c[3] for c in si.chains],
                remote_edges=[sum(1 for e in c[2] if e in inst.flows) for c in si.chains],
                max_link_load=max(load.values()) / inst.hp if load else 0.0,
                mean_link_load=(sum(load.values()) / len(load) / inst.hp) if load else 0.0,
                max_core_load=max(cload.values()) / inst.hp,
                n_frames=sum(inst.nf(f) for f in inst.flows))


def make_instance(task):
    p = dict(DEFAULTS)
    p.update(task["params"])
    if "n_chains" not in task["params"]:
        p["n_chains"] = max(3, p["n_tasks"] // 3)
    alpha = p.pop("alpha")
    beta = p.pop("beta", None)
    for k in ("core_util", "link_util"):
        if isinstance(p.get(k), (int, float)):
            p[k] = (p[k], p[k])
        if isinstance(p.get(k), list):
            p[k] = tuple(p[k])
    si = draw_instance(random.Random(task["seed"]), alpha=1.0, seed=task["seed"], **p)
    return with_beta(si, beta) if beta is not None else with_alpha(si, alpha)


def run_method(m, si, budget, cp_time, seed):
    if m in ("ours", "ours_table", "ours_nocheck"):
        from method_ours import run_ours
        return run_ours(si, budget=budget, cp_time=cp_time, check={"ours": "full", "ours_table": "table", "ours_nocheck": "none"}[m])
    if m == "becker":
        from method_becker import run_becker
        return run_becker(si, budget=budget, cp_time=cp_time)
    if m == "verucchi":
        from method_verucchi import run_verucchi
        return run_verucchi(si, budget=budget, seed=seed)
    if m == "mclean":
        from method_mclean import run_mclean
        return run_mclean(si, budget=budget, iso=False, seed=seed)
    if m == "mclean_iso":
        from method_mclean import run_mclean
        return run_mclean(si, budget=budget, iso=True, seed=seed)
    if m == "mclean_lenient":             # the generous reading (data age, previous frame if the receiver is too early)
        from method_mclean import run_mclean
        return run_mclean(si, budget=budget, iso=False, strict=False, seed=seed)
    if m in ("direct", "direct_first"):
        from method_direct import run_direct
        return run_direct(si, budget=budget, cp_time=cp_time, first=(m == "direct_first"))
    raise ValueError(m)


KEEP = ("ok", "ok_any", "time", "t_first_valid", "t_first_ok", "reason", "worst_ratio", "infeasible",
        "sets", "tried", "gen_nodes", "gen_checks", "gen_rejected", "gen_raised", "gen_completed", "cp_time",
        "set_index", "n_jlds",
        "n_becker_jlds", "jld_time", "da_guaranteed",
        "candidates_total", "candidates_seen", "acyclic", "meet_bounds", "schedulable", "referee_checked",
        "referee_pass", "plain_pass", "exhaustive", "n_jobs", "timed_out", "selected_plain_ok",
        "iterations", "self_valid", "first_valid_referee", "best_cost", "total_time")


def run_task(task):
    import testbed_pipeline as tp
    tp.CP_WORKERS = task["cp_workers"]
    import tsn_merge
    tsn_merge.RULE1_CAP = task.get("rule1_cap")      # Rule 1 state cap for the Check (None = merge_dp default)
    rec = dict(exp=task["exp"], x=task["x"], value=task["value"], rep=task["rep"], method=task["method"],
               seed=task["seed"], params=task["params"], budget=task["budget"], rule1_cap=task.get("rule1_cap"))
    try:
        si = make_instance(task)
        rec["inst"] = inst_stats(si)
        t0 = time.perf_counter()
        r = run_method(task["method"], si, task["budget"], task["cp_time"], task["seed"])
        rec["wall"] = time.perf_counter() - t0
        for k in KEEP:
            if k in r:
                rec[k] = r[k]
        rec["ok_any"] = r.get("ok_any", r["ok"])
        if task.get("dyn") and r.get("sched") is not None:
            # sim v2: the method's own output executed WITHOUT its timetable (runtime_sim.run_dynamic: EDF per core,
            # execution times U(0.5, 1) x WCET, ungated priority network); a JLD set is enforced as precedence
            import runtime_sim as rsim
            dyn = []
            for d in range(5):
                dev = rsim.draw_deviations(si.inst, 10, seed=task["seed"] * 10 + d, bcet=0.5)
                x = rsim.run_dynamic(si.inst, si.chains, r.get("jlds") or [], enforce=bool(r.get("jlds")), hps=10, dev=dev)
                dyn.append([x["viol"], x["sinks"], x["deadline_misses"], x["worst_ratio"] if x["worst_ratio"] != float("inf") else None])
            rec["dyn"] = dyn
        rec["max_da"] = {k: (v if v != float("inf") else None) for k, v in r.get("max_da", {}).items()}
    except Exception as e:  # noqa: BLE001
        rec["error"] = f"{type(e).__name__}: {e}"
        rec["trace"] = traceback.format_exc()[-2000:]
        rec["ok"] = False
        rec["ok_any"] = False
        rec["time"] = None
    return rec


def build_tasks(exp, reps, methods, budget, cp_time, cp_workers, alpha_fixed):
    spec = EXPS[exp]
    tasks = []
    for vi, v in enumerate(spec["values"]):
        for rep in range(reps):
            params = dict(spec["base"])
            params[spec["x"]] = v
            if spec["x"] not in ("alpha", "beta") and "beta" not in params:
                params["alpha"] = alpha_fixed
            seed = (5000 + rep) if spec.get("same_instance") else (20000 + 1000 * vi + rep)
            for m in methods:
                tasks.append(dict(exp=exp, x=spec["x"], value=v, rep=rep, method=m, params=params, seed=seed,
                                 budget=budget, cp_time=cp_time, cp_workers=cp_workers, dyn=spec.get("dyn", False)))
    return tasks


def key_of(t):
    v = t["value"]
    v = list(v) if isinstance(v, tuple) else v            # records store tuples as lists (JSON)
    return (t["exp"], json.dumps(v), t["rep"], t["method"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", default="alpha")
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--budget", type=float, default=600.0)
    ap.add_argument("--cp-time", type=float, default=60.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--cp-workers", type=int, default=4)
    ap.add_argument("--methods", default=",".join(METHODS))
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures"))
    ap.add_argument("--alpha", type=float, default=1.0, help="chain bound factor for the size/load/hops experiments")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--rule1-cap", type=float, default=None,
                    help="Rule 1 state cap for Ours' Check (dense states; resources above it are skipped). 11-02: 2e5 for ucore2/ulink2")
    a = ap.parse_args()
    exps = list(EXPS) if a.exp == "all" else a.exp.split(",")
    methods = a.methods.split(",")
    os.makedirs(a.out, exist_ok=True)
    for exp in exps:
        path = os.path.join(a.out, f"sim_{exp}.jsonl")
        done = set()
        if a.resume and os.path.exists(path):
            with open(path) as f:
                for line in f:
                    try:
                        r = json.loads(line)
                        done.add(key_of(r))
                    except json.JSONDecodeError:
                        pass
        tasks = [t for t in build_tasks(exp, a.reps, methods, a.budget, a.cp_time, a.cp_workers, a.alpha)
                 if key_of(t) not in done]
        for t in tasks:
            t["rule1_cap"] = None if a.rule1_cap is None else int(a.rule1_cap)
        random.Random(1).shuffle(tasks)
        print(f"[{exp}] {len(tasks)} runs to do ({len(done)} already in {path}), {a.workers} workers", flush=True)
        t0 = time.time()
        n_ok = 0
        with open(path, "a") as f, Pool(a.workers) as pool:
            for i, rec in enumerate(pool.imap_unordered(run_task, tasks), 1):
                f.write(json.dumps(rec, default=str) + "\n")
                f.flush()
                n_ok += 1 if rec.get("ok") else 0
                el = time.time() - t0
                eta = el / i * (len(tasks) - i)
                print(f"[{exp}] {i}/{len(tasks)} {rec['x']}={rec['value']} rep {rec['rep']} {rec['method']:11s} "
                      f"ok={rec.get('ok')} any={rec.get('ok_any')} t={rec.get('time') if rec.get('time') is None else round(rec['time'], 2)} "
                      f"{'ERR ' + rec['error'] if 'error' in rec else ''} | elapsed {el / 60:.1f} min, eta {eta / 60:.1f} min", flush=True)
        print(f"[{exp}] done: {n_ok}/{len(tasks)} ok, {(time.time() - t0) / 60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
