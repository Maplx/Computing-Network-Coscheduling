"""test_runtime.py -- sanity checks of runtime_sim: (1) with NO deviation (E = WCET, no jitter, no delay) the runtime
execution must give the same verdict as the referee for the same schedule; (2) a run with deviations in both
dispatch modes (paired draws).  python test_runtime.py [n_inst] [seed0]"""
import random, sys
from common import draw_instance, with_alpha
from method_ours import run_ours
from method_mclean import run_mclean
from verifier import verify_schedule
import runtime_sim as rs

n_inst = int(sys.argv[1]) if len(sys.argv) > 1 else 4
seed0 = int(sys.argv[2]) if len(sys.argv) > 2 else 5000
for s in range(seed0, seed0 + n_inst):
    si = with_alpha(draw_instance(random.Random(s), n_tasks=12, n_chains=4, alpha=1.0, seed=s), 1.2)
    for name, r in (("ours", run_ours(si, budget=60, cp_time=20, check="table")), ("mclean", run_mclean(si, budget=60))):
        sched = r.get("sched")
        if sched is None:
            print(s, name, "no schedule:", r.get("reason", "")[:80]); continue
        ref = verify_schedule(si.inst, si.chains, sched)
        dev0 = rs.draw_deviations(si.inst, 8, seed=1, bcet=1.0)
        z = rs.run(si.inst, si.chains, sched, r.get("jlds"), mode="tt", dev=dev0)
        same = (ref.ok == (z["viol"] == 0 and z["deadline_misses"] == 0))
        print(f"{s} {name:6s} referee ok={ref.ok} worst {ref.worst_ratio:.2f} | runtime no-deviation viol {z['viol']}/{z['sinks']} "
              f"worst {z['worst_ratio']:.2f} misses {z['deadline_misses']}  {'AGREE' if same else 'DISAGREE'}")
        dev = rs.draw_deviations(si.inst, 8, seed=2, bcet=0.5, p_over=0.05, over=0.3, jitter=500, p_fdelay=0.05, fdelay=2000)
        for mode in ("tt", "jld") if r.get("jlds") else ("tt",):
            x = rs.run(si.inst, si.chains, sched, r.get("jlds"), mode=mode, dev=dev)
            print(f"      deviations, mode {mode:3s}: viol {x['viol']}/{x['sinks']} ({100 * x['viol_frac']:.1f} %) worst {x['worst_ratio']:.2f} misses {x['deadline_misses']}")
