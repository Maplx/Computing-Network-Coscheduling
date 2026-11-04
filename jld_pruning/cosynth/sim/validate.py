"""validation of the simulation components (run: python validate.py [n_instances])."""
import random, sys, time
from common import draw_instance
from verifier import verify_schedule
from method_ours import run_ours
from method_becker import run_becker

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    for seed in range(n):
        rng = random.Random(seed)
        si = draw_instance(rng, n_tasks=10, n_es=3, n_sw=4, n_chains=3, alpha=1.5, seed=seed)
        print(f"== instance {seed}: tasks {len(si.inst.tasks)} flows {len(si.inst.flows)} locals {len(si.inst.locals)} chains {[(c[0], len(c[1]), c[3]) for c in si.chains]}")
        r = run_ours(si, budget=60)
        print("  ours  :", {k: v for k, v in r.items() if k not in ("sched", "jlds", "max_da")})
        if r["ok"]:
            res = verify_schedule(si.inst, si.chains, r["sched"], fifo=True, jlds=r["jlds"])
            print("          jld realized:", sum(1 for v in res.jld_realized.values() if v[0]), "/", len(res.jld_realized), " max DA:", r["max_da"])
        b = run_becker(si, budget=60)
        print("  becker:", {k: v for k, v in b.items() if k not in ("sched", "jlds", "max_da", "becker_log")})
        print("          log:", b.get("becker_log"))
