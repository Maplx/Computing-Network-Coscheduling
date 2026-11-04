"""The user's MAIN experiment (singlechain_enhanced_n5_10: identical chain draws,
NONHARM pool, all edges local, no network, no contention) re-done with the new
pruning theory, side by side with the compositional ladder on the SAME gjlds.

Per chain:
  raw ejld / raw gjld                     (as before)
  envelope pass  : dead + impossible ejlds deleted per edge (Lemma 1)
                   -> gjld space after set-level pruning
  exact classes  : REAL, POSS (D* < L), CERT (D^max < L), CERT & REAL,
                   minimal certified antichain (lower-cover test)
                   exact enumeration if raw <= EXACT_CAP, else SAMPLES uniform
                   gjlds -> fractions scaled to raw (marked as estimates)
  compositional  : latency-possible / latency-safe of the enhanced ladder on the
                   same gjlds (any-pivot, as the recorded tables used)
Convention: L = alpha * sum(DISTINCT periods) (user decision 09-15), alpha = 1.
-> figures/exp_prune_main.json, table printed."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / "singlechain"))

import itertools
import json
import math
import random
import time

from ejld_core import EJLD, EPS, build_ejld_set
from ejld_pair import pair_chain_bounds, pair_feasible
from cosynth import Instance
from dacalc import DAGraph
from envelope import classify_edge, windows_of
from singlechain_enhanced_n5_10 import draw_chain
from jld_pruning_singlechain_jld import NONHARM, SEED, _lcm

NS = list(range(int(_sys.argv[1]) if len(_sys.argv) > 1 else 5,
                int(_sys.argv[2]) if len(_sys.argv) > 2 else 9))
REPS = int(_sys.argv[3]) if len(_sys.argv) > 3 else 10
ALPHA = 1.0
EXACT_CAP = 50_000
SAMPLES = 5_000
NET = "--net" in _sys.argv
OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def local_instance(per, L, rng=None):
    n = len(per)
    from cosynth import draw_chain_instance
    if rng is not None:
        inst = draw_chain_instance(per, rng, TG=5, OPEN=2, alpha=ALPHA, L_mode="distinct")
        from dataclasses import replace
        return replace(inst, cu=tuple("cu%d" % t for t in range(n)))
    return Instance(tuple(per), tuple(1 for _ in per), tuple("cu%d" % t for t in range(n)),
                    tuple("S1" for _ in per), tuple((k, k + 1) for k in range(n - 1)),
                    tuple("q3" for _ in range(n - 1)), {}, 5, 2, ((tuple(range(n)), L),))


def compositional(inst, reads, L):
    """(dead, latency-possible, latency-safe) of the enhanced ladder, any-pivot."""
    ne = len(inst.edges)
    ej = [EJLD(inst.data_edge(e), tuple(reads[e])) for e in range(ne)]
    sv = md = su = 0.0
    k = 0
    while k < ne:
        if k + 1 < ne:
            p1, p2 = ej[k], ej[k + 1]
            if not pair_feasible(p1, p2):
                return True, False, False
            rows = pair_chain_bounds(p1, p2)
            maxlb = max(lb for lb, _ in rows)
            minlb = min(lb for lb, _ in rows)
            ub = max(u for _, u in rows)
            jlb, jub = (0.0, 0.0) if k + 2 >= ne else p2.junc_span
            v, d, u = minlb - jub, maxlb - minlb, ub - jlb
            k += 2
        else:
            p = ej[k]
            v, d, u = p.da_min_lb, p.da_max_lb - p.da_min_lb, p.da_max_ub
            k += 1
        sv += v
        md = max(md, d)
        su += u
    return False, sv + md < L - EPS, su < L - EPS


def lower_covers(g, windows):
    """gjlds obtained by making exactly one read one step staler (valid ones)."""
    for e, reads in enumerate(g):
        for l, i in enumerate(reads):
            lo = windows[e][l][0]
            if lo is None or i - 1 < lo:
                continue
            if l and i - 1 < reads[l - 1]:
                continue                       # order preservation
            new = list(reads)
            new[l] = i - 1
            yield g[:e] + (tuple(new),) + g[e + 1:]


def analyse(per):
    hp = _lcm(sorted(set(per)))
    L = int(round(ALPHA * sum(set(per))))
    inst = local_instance(per, L, rng=random.Random(f"{per}-net") if NET else None)
    ne = len(per) - 1
    sets = [[tuple(p.reads) for p in build_ejld_set(inst.data_edge(e))] for e in range(ne)]
    raw = 1
    for s in sets:
        raw *= len(s)
    win = windows_of(inst)
    # --- envelope pass ----------------------------------------------------------
    t0 = time.perf_counter()
    env = [classify_edge(inst, win, e, [list(r) for r in sets[e]], L, net=("gcl" if NET else "ignore")) for e in range(ne)]
    keep = [[sets[e][k] for k in range(len(sets[e])) if not (env[e][k][0] or env[e][k][1])]
            for e in range(ne)]
    t_env = time.perf_counter() - t0
    after = 1
    for s in keep:
        after *= len(s)
    # --- classes ------------------------------------------------------------------
    exact = raw <= EXACT_CAP
    rng = random.Random(hash(tuple(per)) & 0xFFFF)
    if exact:
        gj = itertools.product(*sets)
        n_eval = raw
    else:
        gj = (tuple(rng.choice(s) for s in sets) for _ in range(SAMPLES))
        n_eval = SAMPLES
    c = dict(real=0, poss=0, cert=0, cert_real=0, c_poss=0, c_safe=0, c_dead=0)
    cert_set = set()
    t0 = time.perf_counter()
    for g in gj:
        reads = [list(r) for r in g]
        graph = DAGraph(inst, reads, comm="implicit", net=("gcl" if NET else "ignore"))
        d, _ = graph.dastar()
        real = d is not None
        poss = real and d < L
        cert = False
        if real:
            wr = graph.worst_da()
            cert = wr is not None and wr[0] < L
        c["real"] += real
        c["poss"] += poss
        c["cert"] += cert
        c["cert_real"] += cert and real
        if cert and exact:
            cert_set.add(g)
        cd, cp, cs = compositional(inst, reads, L)
        c["c_dead"] += cd
        c["c_poss"] += cp
        c["c_safe"] += cs
    t_cls = time.perf_counter() - t0
    n_min = None
    if exact:
        n_min = sum(1 for g in cert_set if not any(h in cert_set for h in lower_covers(g, win)))
    scale = 1.0 if exact else raw / SAMPLES
    return dict(per=per, hp=hp, L=L, raw_ejld=sum(len(s) for s in sets), raw=raw,
                env_ejld=sum(len(s) for s in keep), after_env=after, exact=exact, n_eval=n_eval,
                real=c["real"] * scale, poss=c["poss"] * scale, cert=c["cert"] * scale,
                cert_real=c["cert_real"] * scale, min_cert=n_min,
                comp_poss=c["c_poss"] * scale, comp_safe=c["c_safe"] * scale,
                t_env=t_env, t_cls=t_cls)


def gmean(xs):
    xs = [max(float(x), 1.0) for x in xs if x is not None]
    return math.exp(sum(math.log(x) for x in xs) / len(xs)) if xs else float("nan")


def main():
    rng = random.Random(SEED)
    rows = []
    for n in NS:
        for k in range(REPS):
            per = draw_chain(NONHARM, n, rng)
            if per is None:
                continue
            r = analyse(per)
            r["n"] = n
            rows.append(r)
            print(f"N={n} per={per} L={r['L']}: raw={r['raw']:.3g} after_env={r['after_env']:.3g} "
                  f"real={r['real']:.3g} poss={r['poss']:.3g} cert={r['cert']:.3g} "
                  f"cert&real={r['cert_real']:.3g} min={r['min_cert']} | comp poss={r['comp_poss']:.3g} "
                  f"safe={r['comp_safe']:.3g} | {'exact' if r['exact'] else 'sampled'} "
                  f"({r['t_env']:.1f}s env, {r['t_cls']:.0f}s cls)", flush=True)
        (OUT / ("exp_prune_main_net.json" if NET else "exp_prune_main.json")).write_text(json.dumps(rows, indent=1))
    print("\nN | chains | raw gjld | after envelope | REAL | POSS | CERT | CERT&REAL | minimal cert "
          "| comp possible | comp safe   (geo-means, zeros floored to 1; minimal over exact chains only)")
    for n in NS:
        rs = [r for r in rows if r["n"] == n]
        if not rs:
            continue
        ex = [r for r in rs if r["exact"]]
        print(f"{n} | {len(rs)} ({len(ex)} exact) | {gmean([r['raw'] for r in rs]):.3g} | "
              f"{gmean([r['after_env'] for r in rs]):.3g} | {gmean([r['real'] for r in rs]):.3g} | "
              f"{gmean([r['poss'] for r in rs]):.3g} | {gmean([r['cert'] for r in rs]):.3g} | "
              f"{gmean([r['cert_real'] for r in rs]):.3g} | {gmean([r['min_cert'] for r in ex]):.3g} | "
              f"{gmean([r['comp_poss'] for r in rs]):.3g} | {gmean([r['comp_safe'] for r in rs]):.3g}")
    print("done")


if __name__ == "__main__":
    main()
