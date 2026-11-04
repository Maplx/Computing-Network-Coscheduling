"""RQ2: does exact CP-SAT co-synthesis scale on the instance sizes the counting
experiments could not even enumerate?  N = 3..12, NONHARM pool, no size guards,
random placement / queues / GCL, alpha = 1 with L = sum of DISTINCT periods.
Per instance: status, solve time, #jobs, #remote edges, raw gjld count (log10).
-> figures/exp_scaling.json / .png"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import json
import math
import random
import time

from cosynth import Instance, Model, Options, draw_chain_instance, verify
from ejld_core import count_ejlds

POOL = [10, 30, 50, 100]
NS = list(range(3, 13))
REPS = int(_sys.argv[1]) if len(_sys.argv) > 1 else 10
TLIM = 120.0
SEED = 11
OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
WMODE = _sys.argv[2] if len(_sys.argv) > 2 else "w1"      # "w1" | "t4" (W = T//4)
WRAP = (_sys.argv[3] if len(_sys.argv) > 3 else "wrap") == "wrap"
TAG = f"{WMODE}_{'wrap' if WRAP else 'oneshot'}"


def main():
    rng = random.Random(SEED)
    rows = []
    for n in NS:
        for k in range(REPS):
            per = [rng.choice(POOL) for _ in range(n)]
            wc = [1] * n if WMODE == "w1" else [max(1, T // 4) for T in per]
            inst = draw_chain_instance(per, rng, wc=wc)
            jobs = sum(inst.n_jobs(t) for t in range(n))
            lg = sum(math.log10(max(1, count_ejlds(inst.data_edge(e)))) for e in range(n - 1))
            opts = Options(comm="implicit", wrap_reads=WRAP)
            t0 = time.perf_counter()
            mdl = Model(inst, opts)
            tb = time.perf_counter() - t0
            name, dt, sol = mdl.solve(time_limit=TLIM, workers=6)
            ok = None
            if sol is not None:
                ok = not verify(inst, sol, opts)
            # optimum: smallest achievable max DA over ALL gjlds + schedules
            opts2 = Options(comm="implicit", wrap_reads=WRAP, da_bounds=False,
                            objective="min_maxda")
            name2, dt2, sol2 = Model(inst, opts2).solve(time_limit=TLIM, workers=6)
            dastar = sol2.objective if sol2 else None
            dabound = sol2.bound if sol2 else None
            if sol2 is not None:
                assert not verify(inst, sol2, opts2)
            row = dict(n=n, k=k, per=per, wc=wc, hp=inst.hp, L=inst.chains[0][1],
                       jobs=jobs, remote=inst.n_remote(), log10_raw=lg,
                       status=name, t_build=tb, t_solve=dt, verified=ok,
                       max_util=inst.max_util(),
                       maxda=(sol.max_da(inst)[0] if sol else None),
                       opt_status=name2, t_opt=dt2, dastar=dastar, dabound=dabound)
            rows.append(row)
            print(f"N={n} k={k} per={per} hp={inst.hp} jobs={jobs} remote={row['remote']} "
                  f"raw=1e{lg:.1f} util={row['max_util']:.2f}: {name} {dt:.2f}s "
                  f"maxDA={row['maxda']} L={row['L']} | DA*={dastar} ({name2} {dt2:.1f}s, "
                  f"bound {dabound})", flush=True)
        (OUT / f"exp_scaling_{TAG}.json").write_text(json.dumps(rows, indent=1))
    print("done")


if __name__ == "__main__":
    main()
