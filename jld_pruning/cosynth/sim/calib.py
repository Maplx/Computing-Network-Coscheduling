"""calibration probe: where do the methods start to fail?  python calib.py n_tasks util_hi "a1,a2,.." n_inst budget
prints per alpha: success count per method and mean time; plus instance load statistics."""
import random, sys, time
from common import draw_instance, with_alpha
from method_ours import run_ours
from method_becker import run_becker
from method_verucchi import run_verucchi
from method_mclean import run_mclean


def link_load(si):
    inst = si.inst
    load = {}
    for f in inst.flows.values():
        for l in f.route:
            load[l] = load.get(l, 0) + inst.nf(f.name) * f.length
    return max(load.values()) / inst.hp if load else 0.0


def core_load(si):
    inst = si.inst
    load = {}
    for t in inst.tasks.values():
        load[t.cu] = load.get(t.cu, 0) + inst.n(t.name) * t.C
    return max(load.values()) / inst.hp


if __name__ == "__main__":
    n_tasks = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    util_hi = float(sys.argv[2]) if len(sys.argv) > 2 else 0.06
    alphas = [float(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "1.5,1.0,0.8,0.6").split(",")]
    n_inst = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    budget = float(sys.argv[5]) if len(sys.argv) > 5 else 20
    methods = sys.argv[6].split(",") if len(sys.argv) > 6 else ["ours", "becker", "verucchi", "mclean", "mclean_iso"]
    frame_mult = int(sys.argv[7]) if len(sys.argv) > 7 else 1
    base = []
    for seed in range(n_inst):
        si = draw_instance(random.Random(1000 + seed), n_tasks=n_tasks, n_es=3, n_sw=4, n_chains=max(3, n_tasks // 3),
                           util=(0.01, util_hi), alpha=1.0, seed=1000 + seed, frame_mult=frame_mult)
        base.append(si)
        print(f"inst {seed}: tasks {len(si.inst.tasks)} flows {len(si.inst.flows)} locals {len(si.inst.locals)} "
              f"chains {len(si.chains)} lens {[len(c[1]) for c in si.chains]} max link load {link_load(si):.2f} "
              f"max core load {core_load(si):.2f}")
    for a in alphas:
        res = {m: [] for m in methods}
        for si0 in base:
            si = with_alpha(si0, a)
            for m in methods:
                t0 = time.perf_counter()
                if m == "ours":
                    r = run_ours(si, budget=budget, cp_time=min(20, budget))
                elif m == "becker":
                    r = run_becker(si, budget=budget, cp_time=min(20, budget))
                elif m == "verucchi":
                    r = run_verucchi(si, budget=budget)
                elif m == "mclean":
                    r = run_mclean(si, budget=budget, iso=False)
                else:
                    r = run_mclean(si, budget=budget, iso=True)
                res[m].append((r["ok"], r.get("ok_any", r["ok"]), r["time"], r.get("reason", "")[:70]))
        print(f"alpha {a}:")
        for m in methods:
            ok = sum(1 for x in res[m] if x[0]); any_ = sum(1 for x in res[m] if x[1])
            tm = sum(x[2] for x in res[m]) / len(res[m])
            print(f"  {m:11s} ok {ok}/{n_inst} any {any_}/{n_inst} mean time {tm:6.1f}s  " +
                  "; ".join(x[3] for x in res[m] if not x[0])[:200])
