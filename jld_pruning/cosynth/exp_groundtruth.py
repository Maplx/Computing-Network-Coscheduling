"""RQ1: ground truth for the analytic pruning sets.

For SMALL chain instances (every gjld enumerable) classify EVERY gjld twice:
  analytic (the repo's enhanced ladder, compute-only, no CU contention):
      dead pair | impossible (LB >= L) | latency-possible | latency-safe (UB < L)
      + the fixed-GCL best-case network test (gcl-pruned)
  exact (CP-SAT with sigma FIXED to that gjld):
      sched  = a compute+network schedule exists (deadlines, CU NoOverlap, GCL slots)
      real   = sched AND every chain DA < L        (the thing we actually want)
      sched_nc = sched with every task on its own CU (no contention)
Soundness relations checked per gjld:
      dead   => not sched_nc          (dead pairs ignore contention & network)
      impossible / gcl-pruned => not real
      safe and sched => real
Tallies per instance -> figures/exp_groundtruth_<wmode>.json"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import itertools
import json
import random
import time
from dataclasses import replace

import ejld_core
from ejld_core import EJLD, EPS, build_ejld_set, count_ejlds
from ejld_pair import pair_chain_bounds, pair_feasible
from gcl_net import arrival
from cosynth import Instance, Model, Options, draw_chain_instance, verify

POOL = [10, 20, 30]
NS = [3, 4]
REPS = int(_sys.argv[1]) if len(_sys.argv) > 1 else 8
WMODE = _sys.argv[2] if len(_sys.argv) > 2 else "w1"
CMODE = _sys.argv[3] if len(_sys.argv) > 3 else "br"      # "br" buffered+read | "ia" implicit+all
WRAP = (_sys.argv[4] if len(_sys.argv) > 4 else "oneshot") == "wrap"
TAG = f"{WMODE}_{CMODE}_{'wrap' if WRAP else 'oneshot'}"
COMM = "buffered" if CMODE == "br" else "implicit"
RAW_CAP = 1500
SEED = 21
OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def analytic(inst: Instance, reads):
    """-> (dead, impossible, safe) under the enhanced ladder (2-edge segments,
    junction-aware constants, DA semantics/freshness = ejld_core module settings)."""
    L = inst.chains[0][1]
    ne = len(inst.edges)
    ejlds = [EJLD(inst.data_edge(e), tuple(reads[e])) for e in range(ne)]
    sv, md, su = 0.0, 0.0, 0.0
    k = 0
    while k < ne:
        if k + 1 < ne:
            p1, p2 = ejlds[k], ejlds[k + 1]
            if not pair_feasible(p1, p2):
                return True, True, False
            rows = pair_chain_bounds(p1, p2)
            maxlb = max(lb for lb, _ in rows)
            minlb = min(lb for lb, _ in rows)
            ub = max(u for _, u in rows)
            jlb, jub = (0.0, 0.0) if k + 2 >= ne else p2.junc_span
            v, d, u = minlb - jub, maxlb - minlb, ub - jlb
            k += 2
        else:
            p = ejlds[k]
            jlb, jub = (0.0, 0.0)
            v, d, u = p.da_min_lb - jub, p.da_max_lb - p.da_min_lb, p.da_max_ub - jlb
            k += 1
        sv += v
        md = max(md, d)
        su += u
    impossible = sv + md >= L - EPS
    safe = su < L - EPS
    return False, impossible, safe


def gcl_pruned(inst: Instance, reads):
    for e, (p, c) in enumerate(inst.edges):
        route = inst.route(e)
        if not route:
            continue
        for l, i in enumerate(reads[e]):
            if arrival(inst.ports, route, inst.queue[e], inst.TG, inst.OPEN,
                       i * inst.per[p] + inst.wc[p]) > (l + 1) * inst.per[c] - inst.wc[c]:
                return True
    return False


def exact(inst, reads, da_bounds, contention=True):
    inst2 = inst if contention else replace(inst, cu=tuple(f"own{t}" for t in range(len(inst.per))))
    opts = Options(comm=COMM, da_bounds=da_bounds, wrap_reads=WRAP)
    mdl = Model(inst2, opts, sigma_fixed=reads)
    name, dt, sol = mdl.solve(time_limit=20, workers=3)
    if sol is not None:
        errs = verify(inst2, sol, opts)
        assert not errs, errs
        return True
    assert name == "INFEASIBLE", name
    return False


def main():
    rng = random.Random(SEED)
    results = []
    for n in NS:
        done = 0
        while done < REPS:
            per = [rng.choice(POOL) for _ in range(n)]
            wc = [1] * n if WMODE == "w1" else [max(1, T // 4) for T in per]
            inst = draw_chain_instance(per, rng, wc=wc)
            sets = [build_ejld_set(inst.data_edge(e), cap=RAW_CAP) if
                    count_ejlds(inst.data_edge(e)) <= RAW_CAP else None
                    for e in range(n - 1)]
            if any(s is None for s in sets):
                continue
            raw = 1
            for s in sets:
                raw *= len(s)
            if raw > RAW_CAP:
                continue
            t0 = time.perf_counter()
            tally = dict(raw=raw, dead=0, imp=0, poss=0, safe=0, gcl=0, sched=0, real=0,
                         sched_nc=0, real_and_safe=0, poss_and_sched=0, safe_and_sched=0,
                         gcl_and_real=0, viol=[])
            for combo in itertools.product(*sets):
                reads = [list(p.reads) for p in combo]
                dead, imp, safe = analytic(inst, reads)
                g = gcl_pruned(inst, reads)
                sched = exact(inst, reads, da_bounds=False)
                real = sched and exact(inst, reads, da_bounds=True)
                sched_nc = exact(inst, reads, da_bounds=False, contention=False)
                poss = not imp
                tally["dead"] += dead
                tally["imp"] += imp
                tally["poss"] += poss
                tally["safe"] += safe
                tally["gcl"] += g
                tally["sched"] += sched
                tally["real"] += real
                tally["sched_nc"] += sched_nc
                tally["real_and_safe"] += real and safe
                tally["poss_and_sched"] += poss and sched
                tally["safe_and_sched"] += safe and sched
                tally["gcl_and_real"] += g and real
                # soundness
                if dead and sched_nc:
                    tally["viol"].append(("dead-but-sched_nc", reads))
                if imp and real:
                    tally["viol"].append(("impossible-but-real", reads))
                if g and real:
                    tally["viol"].append(("gcl-pruned-but-real", reads))
                if safe and sched and not real:
                    tally["viol"].append(("safe+sched-but-not-real", reads))
                if sched and not sched_nc:
                    tally["viol"].append(("sched-but-not-sched_nc", reads))
            dt = time.perf_counter() - t0
            # free solve (sigma unconstrained within the model's own windows)
            fopts = Options(comm=COMM, wrap_reads=WRAP)
            fname, fdt, fsol = Model(inst, fopts).solve(time_limit=30, workers=3)
            tally["free_status"] = fname
            tally["free_negreads"] = (sum(1 for sg in fsol.sigma for v in sg if v < 0)
                                      if fsol else None)
            if fsol is not None:
                assert not verify(inst, fsol, fopts)
            if fsol is not None and tally["real"] == 0:
                tally["viol"].append(("free-feasible-but-no-candidate-real", fsol.sigma))
            row = dict(n=n, per=per, wc=wc, hp=inst.hp, L=inst.chains[0][1], ecu=inst.ecu,
                       queue=inst.queue, remote=inst.n_remote(), secs=dt, **tally)
            results.append(row)
            print(f"N={n} per={per} ecu={inst.ecu} remote={row['remote']} L={row['L']}: "
                  f"raw={raw} dead={tally['dead']} imp={tally['imp']} poss={tally['poss']} "
                  f"safe={tally['safe']} gcl={tally['gcl']} | sched={tally['sched']} "
                  f"sched_nc={tally['sched_nc']} REAL={tally['real']} "
                  f"real&safe={tally['real_and_safe']} viol={len(tally['viol'])} "
                  f"({dt:.0f}s)", flush=True)
            done += 1
            (OUT / f"exp_groundtruth_{TAG}.json").write_text(json.dumps(results, indent=1))
    print("done")


if __name__ == "__main__":
    main()
