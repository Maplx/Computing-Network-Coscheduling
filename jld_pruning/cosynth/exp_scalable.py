"""RQ6: DAG-scale co-synthesis -- monolithic vs warm-start vs analytic pruning vs
two-phase decomposition, plus the link-capacity precheck.  Layered DAGs of
growing size, alpha = 1, buffered/read (the repo's frame convention) or
implicit/all.  Reported per instance & method: status, time, verified.
-> figures/exp_scalable_<cmode>.json"""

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
from scalable import METHODS

CMODE = _sys.argv[1] if len(_sys.argv) > 1 else "br"
REPS = int(_sys.argv[2]) if len(_sys.argv) > 2 else 3
TLIM = float(_sys.argv[3]) if len(_sys.argv) > 3 else 120.0
SHAPES = [(3, 4, 4, 3), (4, 5, 5, 4), (4, 5, 5, 5, 4), (5, 6, 6, 5), (6, 6, 6, 6, 6), (6, 8, 8, 6)]
SEED = 51
OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
COMM = "buffered" if CMODE == "br" else "implicit"


def main():
    rng = random.Random(SEED)
    rows = []
    for widths in SHAPES:
        for k in range(REPS):
            inst = draw_dag_instance(widths, rng)
            jobs = sum(inst.n_jobs(t) for t in range(len(inst.per)))
            pre = Model(inst, Options(comm=COMM))
            row = dict(widths=widths, k=k, tasks=len(inst.per), edges=len(inst.edges),
                       chains=len(inst.chains), jobs=jobs, remote=inst.n_remote(),
                       util=inst.max_util(), precheck_infeasible=pre.infeasible,
                       precheck_reason=(pre.infeasible_reason if pre.infeasible else None))
            del pre
            for name, fn in METHODS.items():
                st, dt, sol, note = fn(inst, TLIM, comm=COMM)
                ok = (not verify(inst, sol, Options(comm=COMM))) if sol else None
                row[name] = dict(status=st, secs=dt, verified=ok, note=note)
            rows.append(row)
            print(f"{widths} k={k} tasks={row['tasks']} chains={row['chains']} jobs={jobs} "
                  f"remote={row['remote']} util={row['util']:.2f} precheck={row['precheck_reason']} | "
                  + "  ".join(f"{n}: {row[n]['status']} {row[n]['secs']:.0f}s" for n in METHODS),
                  flush=True)
            (OUT / f"exp_scalable_{CMODE}.json").write_text(json.dumps(rows, indent=1))
    print("done")


if __name__ == "__main__":
    main()
