"""RQ4: constructive baselines (Layer-1 style data-aware EDF + greedy GCL frame
placement, three JLD rules) vs the exact co-synthesis on identical chain
instances (same draws as exp_scaling: seed 11, NONHARM pool, N = 3..12).
Reported per instance: feasibility + max DA of each baseline, exact DA*.
-> figures/exp_heuristic_<wmode>.json"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import json
import random
import time

from cosynth import Model, Options, draw_chain_instance, verify
from heuristic import simulate

POOL = [10, 30, 50, 100]
NS = list(range(3, 13))
REPS = int(_sys.argv[1]) if len(_sys.argv) > 1 else 10
WMODE = _sys.argv[2] if len(_sys.argv) > 2 else "w1"
RULES = ("latest-release", "freshest", "induced")
TLIM = 120.0
SEED = 11
OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def main():
    rng = random.Random(SEED)
    rows = []
    for n in NS:
        for k in range(REPS):
            per = [rng.choice(POOL) for _ in range(n)]
            wc = [1] * n if WMODE == "w1" else [max(1, T // 4) for T in per]
            inst = draw_chain_instance(per, rng, wc=wc)
            L = inst.chains[0][1]
            row = dict(n=n, k=k, per=per, hp=inst.hp, L=L, remote=inst.n_remote(),
                       util=inst.max_util())
            for rule in RULES:
                t0 = time.perf_counter()
                ok, mda, _, _ = simulate(inst, rule)
                row[rule] = dict(feasible=ok, maxda=(mda[0] if mda else None),
                                 meets=(ok and mda[0] is not None and mda[0] < L),
                                 secs=time.perf_counter() - t0)
            opts = Options(da_bounds=False, objective="min_maxda")
            name, dt, sol = Model(inst, opts).solve(time_limit=TLIM, workers=4)
            row["exact"] = dict(status=name, dastar=(sol.objective if sol else None),
                                bound=(sol.bound if sol else None), secs=dt)
            rows.append(row)
            print(f"N={n} k={k} per={per} L={L}: " + "  ".join(
                f"{r}: feas={row[r]['feasible']} DA={row[r]['maxda']}" for r in RULES)
                  + f"  | exact DA*={row['exact']['dastar']} ({name} {dt:.1f}s)", flush=True)
        (OUT / f"exp_heuristic_{WMODE}.json").write_text(json.dumps(rows, indent=1))
    print("done")


if __name__ == "__main__":
    main()
