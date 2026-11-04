"""Scalable variants of the exact co-synthesis for DAG-scale instances.

  full          the monolithic model (reference)
  hint          full model warm-started with the induced-JLD EDF schedule
  prune         full model with analytic domain pruning: GCL best-case arrival
                removes producers that cannot reach the consumer in time
  twophase      (1) relaxed model: no link contention (frames only need to fit
                the GCL windows) -> sigma*, starts*;  (2) full model with sigma
                FIXED to sigma* and starts hinted;  (3) fallback: full model
                hinted with (sigma*, starts*) if (2) is infeasible.
Each returns (status, total seconds, solution | None, note)."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import time

from cosynth import Model, Options, verify
from heuristic import simulate


def run_full(inst, tlim, workers=6, **kw):
    opts = Options(**kw)
    name, dt, sol = Model(inst, opts).solve(time_limit=tlim, workers=workers)
    return name, dt, sol, ""


def run_hint(inst, tlim, workers=6, **kw):
    opts = Options(**kw)
    t0 = time.perf_counter()
    ok, mda, sig, starts = simulate(inst, "induced")
    th = time.perf_counter() - t0
    mdl = Model(inst, opts)
    n_h = mdl.add_hint(starts, sig) if starts is not None else 0
    name, dt, sol = mdl.solve(time_limit=tlim, workers=workers)
    return name, dt + th, sol, f"hints={n_h} heur_feasible={ok}"


def run_prune(inst, tlim, workers=6, **kw):
    opts = Options(gcl_solo_prune=True, **kw)
    name, dt, sol = Model(inst, opts).solve(time_limit=tlim, workers=workers)
    return name, dt, sol, ""


def run_twophase(inst, tlim, workers=6, **kw):
    t0 = time.perf_counter()
    o1 = Options(net_contention=False, **kw)
    n1, d1, s1 = Model(inst, o1).solve(time_limit=tlim / 2, workers=workers)
    if s1 is None:
        st = "INFEASIBLE" if n1 == "INFEASIBLE" else "UNKNOWN"
        return st, time.perf_counter() - t0, None, f"phase1={n1}"
    o2 = Options(**kw)
    m2 = Model(inst, o2, sigma_fixed=s1.sigma)
    m2.add_hint(s1.starts, None)
    left = max(5.0, tlim - (time.perf_counter() - t0))
    n2, d2, s2 = m2.solve(time_limit=left / 2, workers=workers)
    if s2 is not None:
        return n2, time.perf_counter() - t0, s2, f"phase1={n1} phase2={n2}"
    m3 = Model(inst, o2)
    m3.add_hint(s1.starts, s1.sigma)
    left = max(5.0, tlim - (time.perf_counter() - t0))
    n3, d3, s3 = m3.solve(time_limit=left, workers=workers)
    return n3, time.perf_counter() - t0, s3, f"phase1={n1} phase2={n2} fallback={n3}"


METHODS = {"full": run_full, "hint": run_hint, "prune": run_prune, "twophase": run_twophase}


if __name__ == "__main__":
    import random
    from dag import draw_dag_instance
    rng = random.Random(7)
    inst = draw_dag_instance((3, 4, 4, 3), rng)
    print(f"tasks={len(inst.per)} chains={len(inst.chains)} jobs={sum(inst.n_jobs(t) for t in range(len(inst.per)))}")
    for name, fn in METHODS.items():
        st, dt, sol, note = fn(inst, 60)
        ok = (not verify(inst, sol)) if sol else None
        print(f"{name:9s}: {st} {dt:.1f}s verify={ok} {note}", flush=True)
