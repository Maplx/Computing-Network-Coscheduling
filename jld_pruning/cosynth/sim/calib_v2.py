"""calib_v2.py -- calibration probe for the v2 instances (realistic loads, L = beta * chain_lb).
    python calib_v2.py <n_tasks> <core_lo,core_hi> <link_lo,link_hi> <betas> <n_inst> <budget> [methods]
prints the instance loads, chain_lb per chain, and per beta the success count / mean time of every method."""
import random, sys, time
from common import draw_instance, with_beta, chain_lb
from calib import link_load, core_load


def run(m, si, budget):
    if m in ("ours", "ours_table"):
        from method_ours import run_ours
        return run_ours(si, budget=budget, cp_time=min(20, budget), check={"ours": "full", "ours_table": "table"}[m])
    if m == "becker":
        from method_becker import run_becker
        return run_becker(si, budget=budget, cp_time=min(20, budget))
    if m == "verucchi":
        from method_verucchi import run_verucchi
        return run_verucchi(si, budget=budget)
    if m in ("mclean", "mclean_iso"):
        from method_mclean import run_mclean
        return run_mclean(si, budget=budget, iso=(m == "mclean_iso"))
    raise ValueError(m)


if __name__ == "__main__":
    n_tasks = int(sys.argv[1])
    core = tuple(float(x) for x in sys.argv[2].split(","))
    link = tuple(float(x) for x in sys.argv[3].split(","))
    betas = [float(x) for x in sys.argv[4].split(",")]
    n_inst, budget = int(sys.argv[5]), float(sys.argv[6])
    methods = sys.argv[7].split(",") if len(sys.argv) > 7 else ["ours_table", "becker", "verucchi", "mclean"]
    base = []
    for s in range(n_inst):
        si = draw_instance(random.Random(7000 + s), n_tasks=n_tasks, n_es=3, n_sw=4, n_chains=max(3, n_tasks // 3),
                           core_util=core, link_util=link, alpha=1.0, seed=7000 + s)
        base.append(si)
        lbs = [chain_lb(si, c[1], c[2]) // 1000 for c in si.chains]
        print(f"inst {s}: tasks {len(si.inst.tasks)} flows {len(si.inst.flows)} chains {len(si.chains)} "
              f"lens {[len(c[1]) for c in si.chains]} lb_ms {lbs} link {link_load(si):.2f} core {core_load(si):.2f} "
              f"draws {si.params.get('draw_attempts')}", flush=True)
    for b in betas:
        res = {m: [] for m in methods}
        for si0 in base:
            si = with_beta(si0, b)
            for m in methods:
                t0 = time.perf_counter()
                try:
                    r = run(m, si, budget)
                    res[m].append((r["ok"], r.get("ok_any", r["ok"]), time.perf_counter() - t0, r.get("reason", "")[:60]))
                except Exception as e:  # noqa: BLE001
                    res[m].append((False, False, time.perf_counter() - t0, f"ERR {type(e).__name__}: {e}"[:60]))
        print(f"beta {b}:", flush=True)
        for m in methods:
            ok = sum(1 for x in res[m] if x[0]); any_ = sum(1 for x in res[m] if x[1])
            tm = sum(x[2] for x in res[m]) / len(res[m])
            print(f"  {m:11s} ok {ok}/{n_inst} any {any_}/{n_inst} mean wall {tm:6.1f}s  " +
                  " | ".join(x[3] for x in res[m] if not x[0])[:230], flush=True)
