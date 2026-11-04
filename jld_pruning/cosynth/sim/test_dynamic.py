"""test_dynamic.py -- the paper's Lemma 1 in a dynamic runtime: execute the JLD set of our method (and the timetable
of McLean, which has no JLDs) with work-conserving non-preemptive EDF per core, ungated priority network, execution
times U(bcet, 1) x WCET.  Lemma 1 predicts: with the JLDs enforced, every sink job whose chain jobs met their deadlines
has DA <= L.  python test_dynamic.py [n_inst] [seed0] [bcet]"""
import random, sys
from common import draw_instance, with_alpha
from method_ours import run_ours
from method_mclean import run_mclean
import runtime_sim as rs

n_inst = int(sys.argv[1]) if len(sys.argv) > 1 else 4
seed0 = int(sys.argv[2]) if len(sys.argv) > 2 else 5000
bcet = float(sys.argv[3]) if len(sys.argv) > 3 else 0.5
for s in range(seed0, seed0 + n_inst):
    si = with_alpha(draw_instance(random.Random(s), n_tasks=12, n_chains=4, alpha=1.0, seed=s), 1.2)
    ro = run_ours(si, budget=60, cp_time=20, check="table")
    rm = run_mclean(si, budget=60)
    for rep in range(3):
        dev = rs.draw_deviations(si.inst, 8, seed=100 + rep, bcet=bcet)
        line = f"{s} rep {rep}:"
        if ro.get("jlds") is not None:
            for enf in (True, False):
                x = rs.run_dynamic(si.inst, si.chains, ro["jlds"], enforce=enf, dev=dev)
                line += f"  ours({len(ro['jlds'])} JLDs, {'enforced' if enf else 'ignored'}) viol {x['viol']}/{x['sinks']} misses {x['deadline_misses']} worst {x['worst_ratio']:.2f} |"
        x = rs.run_dynamic(si.inst, si.chains, [], enforce=False, dev=dev)
        line += f"  no-JLD EDF (= any timetable method) viol {x['viol']}/{x['sinks']} misses {x['deadline_misses']} worst {x['worst_ratio']:.2f}"
        print(line, flush=True)
