"""Re-run McLean (strict, as published) on the recorded alpha-sweep instances and replace the 'mclean' records:
the earlier lenient records are kept under the name 'mclean_lenient'.   python rerun_mclean_alpha.py [workers]"""
import json, os, random, sys, time
from multiprocessing import Pool

import common  # noqa: F401
from common import draw_instance, with_alpha
from run_sim import inst_stats, KEEP

ALPHAS = [2.0, 1.5, 1.2, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5]
PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures", "sim_alpha.jsonl")
BUDGET = 60.0


def one(task):
    from method_mclean import run_mclean
    alpha, rep = task
    seed = 5000 + rep
    si = with_alpha(draw_instance(random.Random(seed), n_tasks=12, n_chains=4, alpha=1.0, seed=seed), alpha)
    rec = dict(exp="alpha", x="alpha", value=alpha, rep=rep, method="mclean", seed=seed,
               params=dict(n_tasks=12, n_chains=4, alpha=alpha), budget=BUDGET, inst=inst_stats(si))
    t0 = time.perf_counter()
    r = run_mclean(si, budget=BUDGET, iso=False, strict=True, seed=seed)
    rec["wall"] = time.perf_counter() - t0
    for k in KEEP:
        if k in r:
            rec[k] = r[k]
    rec["ok_any"] = r.get("ok_any", r["ok"])
    rec["max_da"] = {k: (v if v != float("inf") else None) for k, v in r.get("max_da", {}).items()}
    return rec


if __name__ == "__main__":
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    recs = [json.loads(l) for l in open(PATH)]
    n_ren = 0
    for r in recs:
        if r["method"] == "mclean":
            r["method"] = "mclean_lenient"; n_ren += 1
    print(f"renamed {n_ren} lenient records", flush=True)
    tasks = [(a, rep) for a in ALPHAS for rep in range(20)]
    t0 = time.time()
    with Pool(workers) as pool:
        for i, rec in enumerate(pool.imap_unordered(one, tasks), 1):
            recs.append(rec)
            print(f"{i}/{len(tasks)} alpha={rec['value']} rep {rec['rep']} ok={rec['ok']} t={rec.get('time', 0):.2f} "
                  f"{rec.get('reason', '')[:70]} | {(time.time() - t0) / 60:.1f} min", flush=True)
    with open(PATH, "w") as f:
        for r in recs:
            f.write(json.dumps(r, default=str) + "\n")
    print("written", PATH)
