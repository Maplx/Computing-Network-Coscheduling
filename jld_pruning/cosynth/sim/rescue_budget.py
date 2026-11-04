"""Rerun Ours alone, with a larger budget, on the seeds whose first run ended in 'budget exhausted'.
   python rescue_budget.py ucore2,ulink2 600   -> figures/sim_<exp>_rescue<budget>.jsonl (restartable)."""
import json, os, sys, time
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, ".")
import common  # noqa
import testbed_pipeline as tp
from run_sim import make_instance, run_method, KEEP


def one(task):
    tp.CP_WORKERS = 2
    si = make_instance(task)
    r = run_method("ours", si, task["budget"], 20.0, task["seed"])
    out = dict(exp=task["exp"], value=task["value"], rep=task["rep"], method="ours", budget=task["budget"], seed=task["seed"])
    out.update({k: r[k] for k in KEEP if k in r})
    return out


if __name__ == "__main__":
    exps, budget = sys.argv[1].split(","), float(sys.argv[2])
    for exp in exps:
        recs = [json.loads(l) for l in open(f"figures/sim_{exp}.jsonl")]
        todo = [r for r in recs if r["method"] == "ours" and "budget" in r["reason"]]
        path = f"figures/sim_{exp}_rescue{int(budget)}.jsonl"
        done = set()
        if os.path.exists(path):
            done = {(json.loads(l)["value"], json.loads(l)["rep"]) for l in open(path)}
        tasks = [dict(r, budget=budget) for r in todo if (r["value"], r["rep"]) not in done]
        print(f"[{exp}] {len(todo)} budget-exhausted Ours runs, {len(tasks)} to do at budget {budget}s", flush=True)
        t0 = time.time()
        with ProcessPoolExecutor(6) as ex, open(path, "a") as f:
            for i, out in enumerate(ex.map(one, tasks), 1):
                f.write(json.dumps(out) + "\n"); f.flush()
                print(f"[{exp}] {i}/{len(tasks)} {out['value']} rep {out['rep']} ok={out['ok']} t={out['time']:.0f} {out['reason'][:40]} | {(time.time()-t0)/60:.1f} min", flush=True)
