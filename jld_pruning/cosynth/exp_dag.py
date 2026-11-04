"""RQ2b: exact co-synthesis on layered multi-chain DAGs -- where does CP-SAT
stop scaling?  Grid over layer widths x WCET mode; alpha = 1; feasibility
solve (all chain bounds) + min_slack optimisation (max_c DA_c - L_c).
-> figures/exp_dag_<wmode>.json"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import json
import random
import time

from cosynth import Model, Options, verify
from dag import draw_dag_instance

WMODE = _sys.argv[1] if len(_sys.argv) > 1 else "w1"
REPS = int(_sys.argv[2]) if len(_sys.argv) > 2 else 4
TLIM = float(_sys.argv[3]) if len(_sys.argv) > 3 else 120.0
SHAPES = [(1, 3, 1), (2, 2, 2), (2, 3, 3, 2), (3, 3, 3, 3), (3, 4, 4, 3), (4, 4, 4, 4),
          (3, 4, 4, 4, 3), (4, 5, 5, 4), (4, 5, 5, 5, 4), (5, 6, 6, 5)]
SEED = 41
OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def main():
    rng = random.Random(SEED)
    rows = []
    for widths in SHAPES:
        for k in range(REPS):
            inst = draw_dag_instance(widths, rng, wmode=WMODE)
            jobs = sum(inst.n_jobs(t) for t in range(len(inst.per)))
            opts = Options()
            t0 = time.perf_counter()
            mdl = Model(inst, opts)
            tb = time.perf_counter() - t0
            name, dt, sol = mdl.solve(time_limit=TLIM, workers=6)
            ok = (not verify(inst, sol, opts)) if sol else None
            opts2 = Options(da_bounds=False, objective="min_slack")
            name2, dt2, sol2 = Model(inst, opts2).solve(time_limit=TLIM, workers=6)
            if sol2:
                assert not verify(inst, sol2, opts2)
            row = dict(widths=widths, k=k, tasks=len(inst.per), edges=len(inst.edges),
                       chains=len(inst.chains), jobs=jobs, hp=inst.hp, remote=inst.n_remote(),
                       util=inst.max_util(), status=name, t_build=tb, t_solve=dt, verified=ok,
                       opt_status=name2, t_opt=dt2,
                       slack=(sol2.objective if sol2 else None),
                       slack_bound=(sol2.bound if sol2 else None))
            rows.append(row)
            print(f"{widths} k={k} tasks={row['tasks']} edges={row['edges']} chains={row['chains']} "
                  f"jobs={jobs} remote={row['remote']} util={row['util']:.2f}: {name} {dt:.1f}s | "
                  f"slack*={row['slack']} bound={row['slack_bound']} ({name2} {dt2:.1f}s)", flush=True)
            (OUT / f"exp_dag_{WMODE}.json").write_text(json.dumps(rows, indent=1))
    print("done")


if __name__ == "__main__":
    main()
