"""RQ5: the latency FRONTIER -- analytic thresholds vs the exact optimum.

Per random chain (user's one-shot candidate space, enhanced ladder, sink DA):
  a_poss  = min over gjlds of the analytic lower-bound term (sum v + max d):
            the smallest L at which SOME gjld is latency-possible   (a lower
            bound on the true optimum)
  a_safe  = min over gjlds of sum u (the smallest L at which some gjld is
            latency-safe; separable => sum of per-segment minima)
  DA*     = exact smallest achievable max DA over ALL gjlds + schedules
            (CP-SAT, objective min_maxda), in four models:
              nc_nonet : no CU contention, network ignored  (the analytic layer's world)
              nonet    : CU contention, network ignored
              oneshot  : full model, one-shot reads (user's candidate space)
              wrap     : full model, periodic steady state
All normalised by sum(distinct periods) -> alpha units.
-> figures/exp_frontier_<wmode>.json"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import json
import random
import time
from dataclasses import replace

from ejld_core import build_ejld_set, count_ejlds
from ejld_pair import pair_chain_bounds, pair_feasible
from cosynth import Model, Options, draw_chain_instance, verify

POOL = [10, 30, 50, 100]
NS = list(range(3, 9))
REPS = int(_sys.argv[1]) if len(_sys.argv) > 1 else 10
WMODE = _sys.argv[2] if len(_sys.argv) > 2 else "w1"
SET_CAP, PAIR_CAP = 2000, 60_000
TLIM = 120.0
SEED = 31
OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def segments(inst):
    """[items[(v,d,u)]] over 2-edge segments (odd tail = 1 edge), dead pairs
    removed; None if a set / pair space exceeds the caps."""
    ne = len(inst.edges)
    sets = []
    for e in range(ne):
        de = inst.data_edge(e)
        if count_ejlds(de) > SET_CAP:
            return None
        sets.append(build_ejld_set(de))
    segs, k = [], 0
    while k < ne:
        if k + 1 < ne:
            S1, S2 = sets[k], sets[k + 1]
            if len(S1) * len(S2) > PAIR_CAP:
                return None
            items = []
            last = k + 2 >= ne
            for p in S1:
                for q in S2:
                    if not pair_feasible(p, q):
                        continue
                    rows = pair_chain_bounds(p, q)
                    maxlb = max(lb for lb, _ in rows)
                    minlb = min(lb for lb, _ in rows)
                    ub = max(u for _, u in rows)
                    jlb, jub = (0.0, 0.0) if last else q.junc_span
                    items.append((minlb - jub, maxlb - minlb, ub - jlb))
            segs.append(items)
            k += 2
        else:
            segs.append([(p.da_min_lb, p.da_max_lb - p.da_min_lb, p.da_max_ub) for p in sets[k]])
            k += 1
    return segs


def analytic_thresholds(segs):
    """(min over gjlds of sum v + max d, min over gjlds of sum u)."""
    if any(not it for it in segs):
        return float("inf"), float("inf")
    st = {0.0: 0.0}                           # maxd -> min sum v
    for items in segs:
        h = {}
        for v, d, _ in items:
            h[d] = min(h.get(d, float("inf")), v)
        nd = {}
        for D, S in st.items():
            for d, v in h.items():
                D2 = max(D, d)
                nd[D2] = min(nd.get(D2, float("inf")), S + v)
        st = nd
    a_poss = min(S + D for D, S in st.items())
    # SOUND variant: pivot restricted to the LAST segment (every sink chain is
    # realized; an interior pivot chain may be skipped downstream -- see the
    # [100,100,10,50] counterexample: LB_all 85 vs true optimum 44)
    a_poss_last = (sum(min(v for v, _, _ in items) for items in segs[:-1])
                   + min(v + d for v, d, _ in segs[-1]))
    a_safe = sum(min(u for _, _, u in items) for items in segs)
    return a_poss, a_poss_last, a_safe


def dastar(inst, **kw):
    opts = Options(da_bounds=False, objective="min_maxda", **kw)
    name, dt, sol = Model(inst, opts).solve(time_limit=TLIM, workers=5)
    if sol is None:
        return None, None, name, dt
    assert not verify(inst, sol, opts)
    return sol.objective, sol.bound, name, dt


def main():
    rng = random.Random(SEED)
    rows = []
    for n in NS:
        done, tries = 0, 0
        while done < REPS and tries < 400:
            tries += 1
            per = [rng.choice(POOL) for _ in range(n)]
            wc = [1] * n if WMODE == "w1" else [max(1, T // 4) for T in per]
            inst = draw_chain_instance(per, rng, wc=wc)
            segs = segments(inst)
            if segs is None:
                continue
            a_poss, a_poss_last, a_safe = analytic_thresholds(segs)
            base = sum(set(per))
            t0 = time.perf_counter()
            nc = replace(inst, cu=tuple(f"own{t}" for t in range(n)))
            r_ncnn = dastar(nc, comm="buffered", wrap_reads=False, ignore_net=True)
            r_nn = dastar(inst, comm="buffered", wrap_reads=False, ignore_net=True)
            r_os = dastar(inst, comm="buffered", wrap_reads=False)
            r_wr = dastar(inst, comm="implicit", wrap_reads=True)
            row = dict(n=n, per=per, wc=wc, hp=inst.hp, base=base, ecu=inst.ecu,
                       remote=inst.n_remote(), util=inst.max_util(),
                       a_poss=a_poss, a_poss_last=a_poss_last, a_safe=a_safe,
                       da_ncnn=r_ncnn[0], da_nn=r_nn[0], da_os=r_os[0], da_wr=r_wr[0],
                       bd_ncnn=r_ncnn[1], bd_nn=r_nn[1], bd_os=r_os[1], bd_wr=r_wr[1],
                       st=[r_ncnn[2], r_nn[2], r_os[2], r_wr[2]],
                       secs=time.perf_counter() - t0)
            rows.append(row)
            fmt = lambda x: "inf" if x is None or x == float("inf") else f"{x / base:.2f}"
            print(f"N={n} per={per} ecu={inst.ecu} rem={row['remote']} base={base}: "
                  f"a_poss={fmt(a_poss)} a_poss_last={fmt(a_poss_last)} | DA* nc/nonet={fmt(r_ncnn[0])} nonet={fmt(r_nn[0])} "
                  f"oneshot={fmt(r_os[0])} wrap={fmt(r_wr[0])} | a_safe={fmt(a_safe)} "
                  f"st={row['st']} ({row['secs']:.0f}s)", flush=True)
            done += 1
        (OUT / f"exp_frontier_{WMODE}.json").write_text(json.dumps(rows, indent=1))
    print("done")


if __name__ == "__main__":
    main()
