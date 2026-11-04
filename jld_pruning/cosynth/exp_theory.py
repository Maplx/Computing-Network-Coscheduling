"""Theory experiments (single chains, no contention, network ignored = the
analytic world of the compositional framework).

E2  tightness ladder per gjld: compositional per-edge LB (sound last-pivot),
    compositional segment (pair) LB (sound last-pivot), exact SUFFIX relaxations
    w = 1..N-1 (max cycle ratio of the partial graph with the last w edges),
    exact D*.  Also the UB side: compositional UB vs D* (certificate slack).
E3  branch-and-bound over the graph-JLD space with the exact suffix bound
    (edges assigned sink -> source), searching the gjld with minimal D*:
    nodes visited vs raw space, optimum cross-checked against CP-SAT.
E1  per-gjld evaluation time of the cycle-ratio calculus.
-> figures/exp_theory.json"""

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

from ejld_core import EJLD, EPS, build_ejld_set, count_ejlds
from ejld_pair import pair_chain_bounds, pair_feasible
from cosynth import Model, Options, draw_chain_instance
from dacalc import DAGraph

POOL = [10, 30, 50, 100]
NS = list(range(3, 9))
REPS = int(_sys.argv[1]) if len(_sys.argv) > 1 else 6
SET_CAP = 400
RAW_CAP = 20_000          # explicit ladder only below this
SEED = 61
OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def comp_terms(inst, reads):
    """(dead, LB_edge_last, LB_pair_last, UB_edge, UB_pair): compositional bounds
    with the pivot on the LAST segment (sound)."""
    ne = len(inst.edges)
    ej = [EJLD(inst.data_edge(e), tuple(reads[e])) for e in range(ne)]
    v_e = [p.da_min_lb for p in ej]
    d_e = [p.da_max_lb - p.da_min_lb for p in ej]
    u_e = [p.da_max_ub for p in ej]
    jub_e = [p.junc_span[1] for p in ej[:-1]]
    jlb_e = [p.junc_span[0] for p in ej[:-1]]
    lb_edge = sum(v_e) + d_e[-1] - sum(jub_e)
    ub_edge = sum(u_e) - sum(jlb_e)
    segs, k, dead = [], 0, False
    while k < ne:
        if k + 1 < ne:
            p1, p2 = ej[k], ej[k + 1]
            if not pair_feasible(p1, p2):
                dead = True
                break
            rows = pair_chain_bounds(p1, p2)
            maxlb = max(lb for lb, _ in rows)
            minlb = min(lb for lb, _ in rows)
            ub = max(u for _, u in rows)
            jlb, jub = (0.0, 0.0) if k + 2 >= ne else p2.junc_span
            segs.append((minlb - jub, maxlb - minlb, ub - jlb))
            k += 2
        else:
            p = ej[k]
            segs.append((p.da_min_lb, p.da_max_lb - p.da_min_lb, p.da_max_ub))
            k += 1
    if dead:
        return True, None, None, None, None
    lb_pair = sum(v for v, _, _ in segs) + segs[-1][1]
    ub_pair = sum(u for _, _, u in segs)
    return False, lb_edge, lb_pair, ub_edge, ub_pair


def suffix_bounds(inst, reads):
    """[D* of the partial graph with the last w edges, w = 1..ne]."""
    ne = len(inst.edges)
    out = []
    for w in range(1, ne + 1):
        sig = [None] * (ne - w) + [reads[e] for e in range(ne - w, ne)]
        d, _ = DAGraph(inst, sig, net="ignore").dastar()
        # admissible prefix constant: every unassigned edge adds >= one producer execution
        out.append(None if d is None else d + sum(inst.wc[:ne - w]))
    return out


def bnb_min_dastar(inst, sets, ub_init=None):
    """Branch-and-bound, edges assigned from the SINK edge backwards; bound =
    exact D* of the suffix partial graph (Theorem 4). Returns (best D*, best
    gjld, nodes visited, leaves evaluated)."""
    ne = len(inst.edges)
    best = [ub_init if ub_init is not None else float("inf"), None]
    stats = dict(nodes=0, leaves=0)

    def rec(e, sig):
        for reads in sets[e]:
            sig[e] = reads
            stats["nodes"] += 1
            d, _ = DAGraph(inst, sig, net="ignore").dastar()
            if d is not None:
                d += sum(inst.wc[:e])              # admissible prefix constant (Theorem 4)
            if d is None or d >= best[0]:          # infeasible or cannot improve
                continue
            if e == 0:
                stats["leaves"] += 1
                best[0], best[1] = d, [list(r) for r in sig]
            else:
                rec(e - 1, sig)
        sig[e] = None

    rec(ne - 1, [None] * ne)
    return best[0], best[1], stats["nodes"], stats["leaves"]


def main():
    rng = random.Random(SEED)
    rows = []
    for n in NS:
        done, tries = 0, 0
        while done < REPS and tries < 500:
            tries += 1
            per = [rng.choice(POOL) for _ in range(n)]
            inst = draw_chain_instance(per, rng)
            inst = replace(inst, cu=tuple(f"own{t}" for t in range(n)))
            if any(count_ejlds(inst.data_edge(e)) > SET_CAP for e in range(n - 1)):
                continue
            sets = [[p.reads for p in build_ejld_set(inst.data_edge(e))] for e in range(n - 1)]
            raw = 1
            for s in sets:
                raw *= len(s)
            base = sum(set(per))
            t0 = time.perf_counter()
            bd, bg, nodes, leaves = bnb_min_dastar(inst, sets)
            t_bnb = time.perf_counter() - t0
            o = Options(comm="buffered", wrap_reads=False, ignore_net=True, da_bounds=False,
                        objective="min_maxda")
            t0 = time.perf_counter()
            name, dt, sol = Model(inst, o).solve(time_limit=120, workers=6)
            t_cp = time.perf_counter() - t0
            cp_opt = sol.objective if sol else None
            row = dict(n=n, per=per, base=base, raw=raw, bnb_opt=bd, cp_opt=cp_opt,
                       cp_status=name, nodes=nodes, leaves=leaves, t_bnb=t_bnb, t_cp=t_cp)
            if raw <= RAW_CAP:
                gj = list(itertools.product(*sets))
            else:
                gj = [tuple(rng.choice(s) for s in sets) for _ in range(2000)]
            lad = dict(n_eval=0, dead=0, infeasible=0, unsound_edge=0, unsound_pair=0,
                       gap_edge=[], gap_pair=[], gap_suffix=[[] for _ in range(n - 1)],
                       gap_ub_edge=[], gap_ub_pair=[], gap_ub_exact=[], cert_comp=0,
                       cert_exact=0, t_calc=0.0, k2=0, kinfo=0)
            for g in gj:
                reads = [list(r) for r in g]
                dead, lbe, lbp, ube, ubp = comp_terms(inst, reads)
                t0 = time.perf_counter()
                dstar, info = DAGraph(inst, reads, net="ignore").dastar()
                lad["t_calc"] += time.perf_counter() - t0
                lad["n_eval"] += 1
                if dead:
                    lad["dead"] += 1
                    assert dstar is None, "dead pair but realizable?"
                    continue
                if dstar is None:
                    lad["infeasible"] += 1
                    continue
                if info:
                    lad["kinfo"] += 1
                    lad["k2"] += info["k"] >= 2
                lad["unsound_edge"] += lbe > dstar + EPS
                lad["unsound_pair"] += lbp > dstar + EPS
                lad["gap_edge"].append(dstar - lbe)
                lad["gap_pair"].append(dstar - lbp)
                lad["gap_ub_edge"].append(ube - dstar)
                lad["gap_ub_pair"].append(ubp - dstar)
                U, _ = DAGraph(inst, reads, net="ignore").worst_da()
                lad["gap_ub_exact"].append(U - dstar)
                L = base                                    # alpha = 1
                lad["cert_comp"] += ubp < L
                lad["cert_exact"] += U < L
                for w, d in enumerate(suffix_bounds(inst, reads)):
                    lad["gap_suffix"][w].append(dstar - d)
            mean = lambda xs: (sum(xs) / len(xs)) if xs else None
            row.update(n_eval=lad["n_eval"], dead=lad["dead"], infeasible=lad["infeasible"],
                       unsound_edge=lad["unsound_edge"], unsound_pair=lad["unsound_pair"],
                       gap_edge=mean(lad["gap_edge"]), gap_pair=mean(lad["gap_pair"]),
                       gap_suffix=[mean(x) for x in lad["gap_suffix"]],
                       gap_ub_edge=mean(lad["gap_ub_edge"]), gap_ub_pair=mean(lad["gap_ub_pair"]),
                       gap_ub_exact=mean(lad["gap_ub_exact"]), cert_comp=lad["cert_comp"],
                       cert_exact=lad["cert_exact"],
                       t_calc_per_gjld=lad["t_calc"] / max(lad["n_eval"], 1),
                       k2=lad["k2"], kinfo=lad["kinfo"])
            rows.append(row)
            print(f"N={n} per={per} raw={raw}: B&B opt={bd} nodes={nodes} ({t_bnb:.1f}s) | CP opt={cp_opt} "
                  f"({name} {t_cp:.1f}s) | ladder n={lad['n_eval']} dead={lad['dead']} "
                  f"unsound edge/pair={lad['unsound_edge']}/{lad['unsound_pair']} "
                  f"gap edge={row['gap_edge']} pair={row['gap_pair']} suffix={row['gap_suffix']} "
                  f"ub edge={row['gap_ub_edge']} pair={row['gap_ub_pair']} exact={row['gap_ub_exact']} "
                  f"cert@1 comp/exact={row['cert_comp']}/{row['cert_exact']} k>=2: {lad['k2']}/{lad['kinfo']} "
                  f"calc {row['t_calc_per_gjld']*1e3:.2f} ms/gjld", flush=True)
            done += 1
        (OUT / "exp_theory.json").write_text(json.dumps(rows, indent=1))
    print("done")


if __name__ == "__main__":
    main()
