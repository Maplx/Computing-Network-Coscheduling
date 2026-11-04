"""calibration of the higher-load setting: achieved loads and per-method behaviour/time.
python calib2.py [n_inst] [budget] [alpha]"""
import random, sys, time
from common import draw_instance, with_alpha
from run_sim import DEFAULTS, inst_stats, run_method
import testbed_pipeline as tp

if __name__ == "__main__":
    n_inst = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    budget = float(sys.argv[2]) if len(sys.argv) > 2 else 120
    alpha = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    tp.CP_WORKERS = 4
    for n_tasks in (12, 16, 24, 32):
        for seed in range(n_inst):
            p = dict(DEFAULTS); p["n_tasks"] = n_tasks; p["n_chains"] = max(3, n_tasks // 3); p.pop("alpha")
            si = with_alpha(draw_instance(random.Random(700 + seed), seed=700 + seed, **p), alpha)
            st = inst_stats(si)
            print(f"== n_tasks {n_tasks} seed {700 + seed}: flows {st['n_flows']} frames/hp {st['n_frames']} max link {st['max_link_load']:.2f} "
                  f"mean link {st['mean_link_load']:.2f} max core {st['max_core_load']:.2f} draws {si.params.get('draw_attempts')}", flush=True)
            for m in ("ours", "becker", "mclean", "verucchi"):
                t0 = time.perf_counter()
                r = run_method(m, si, budget if m != "verucchi" else min(budget, 60), min(60, budget), seed)
                print(f"   {m:9s} ok={r['ok']} t={r['time']:.1f} wall={time.perf_counter() - t0:.1f} {r.get('reason', '')[:80]}", flush=True)
