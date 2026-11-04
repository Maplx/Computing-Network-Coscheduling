"""Validation + scale experiment for antichain.py (ANTICHAIN.md Sec. 7).

Part A (brute force, small instances): single chains and layered DAGs, both boundary
conventions.  Per instance: raw gjlds, certified (threshold form) vs certified
(exact worst age, dacalc T5, floor semantics), minimal certified by brute force
(true pairwise minimality) vs the algorithm, Phase-1 candidates, times.
Part B (algorithm only): the main-experiment chains (NONHARM, N=5..8, identical
draws to exp_prune_main / singlechain_enhanced_n5_10) and the exp_dag DAG shapes,
all-local, W=1: raw gjlds (DP count) vs #minimal certified vs time.
-> figures/exp_antichain.json"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / "singlechain"))

PARTS = _sys.argv.pop(2) if len(_sys.argv) > 2 else "AB"   # before exp_prune_main parses argv

import json
import math
import random
import time
from dataclasses import replace

from antichain import brute_force, expand_factored, minimal_certified, minimal_certified_factored, raw_count
from cosynth import Instance
from dag import draw_dag_instance
from ejld_core import count_ejlds
from envelope import windows_of
from exp_prune_main import local_instance
from singlechain_enhanced_n5_10 import draw_chain
from jld_pruning_singlechain_jld import NONHARM, SEED
import ejld_core
ejld_core.FRESHNESS_POLICY = "strict"   # 09-21 user ruling: register tie keeps the NEW value

OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
REPS = int(_sys.argv[1]) if len(_sys.argv) > 1 else 6
BF_CAP = 60_000


def all_local(inst):
    n = len(inst.per)
    return replace(inst, ecu=tuple("S1" for _ in range(n)), cu=tuple(f"cu{t}" for t in range(n)))


def chain_instance(per, L, wc=None):
    n = len(per)
    wc = tuple(wc) if wc else tuple(1 for _ in per)
    return Instance(tuple(per), wc, tuple(f"cu{t}" for t in range(n)), tuple("S1" for _ in per),
                    tuple((k, k + 1) for k in range(n - 1)), tuple("q3" for _ in range(n - 1)),
                    {}, 5, 2, ((tuple(range(n)), L),))


def validate(inst, label, boundary, rows):
    win = windows_of(inst)
    raw = raw_count(win)
    if raw > BF_CAP:
        return False
    st = {}
    t0 = time.perf_counter()
    mins = minimal_certified(inst, win, boundary=boundary, stats=st)
    t_alg = time.perf_counter() - t0
    t0 = time.perf_counter()
    bf = brute_force(inst, win, boundary=boundary, exact=True, cap=BF_CAP)
    t_bf = time.perf_counter() - t0
    same = sorted(map(str, mins)) == sorted(map(str, bf["minimal"]))
    fac, pinned, total = minimal_certified_factored(inst, win, boundary=boundary)
    same_fac = total == len(mins) and sorted(map(str, expand_factored(inst, fac, pinned))) == sorted(map(str, mins))
    same = same and same_fac
    jobs = sum(inst.n_jobs(t) for t in range(len(inst.per)))
    row = dict(part="A", label=label, boundary=boundary, per=list(inst.per), wc=list(inst.wc),
               edges=len(inst.edges), chains=len(inst.chains), jobs=jobs,
               empty_windows=sum(1 for w in win for lo, _ in w if lo is None),
               raw=raw, cert=bf["n_cert"], cert_exact=bf["n_cert_exact"], dead=bf["dead"],
               n_min_bf=len(bf["minimal"]), n_min_alg=len(mins), candidates=st["candidates"],
               components=len(fac), same=same, t_alg=t_alg, t_bf=t_bf)
    rows.append(row)
    print(f"[A] {label:22s} {boundary:9s} per={list(inst.per)} edges={row['edges']} chains={row['chains']} "
          f"jobs={jobs} empty={row['empty_windows']}: raw={raw} dead={row['dead']} cert={row['cert']} exact={row['cert_exact']} "
          f"| minimal bf={row['n_min_bf']} alg={row['n_min_alg']} cand={row['candidates']} "
          f"{'OK' if same else 'MISMATCH'} | {t_alg*1e3:.1f} ms vs {t_bf:.2f} s", flush=True)
    if not same:
        print("   alg:", mins)
        print("   bf :", bf["minimal"])
    return True


def part_a(rows):
    rng = random.Random(7)
    # single chains, small pools
    for pool in ([10, 20, 30], [10, 30, 50], [20, 30, 60]):
        for n in (3, 4, 5):
            done, tries = 0, 0
            while done < REPS and tries < 200:
                tries += 1
                per = [rng.choice(pool) for _ in range(n)]
                L = sum(set(per))
                for wmode in ("w1", "w4"):
                    wc = None if wmode == "w1" else [max(1, T // 4) for T in per]
                    inst = chain_instance(per, L, wc)
                    ok = False
                    for b in ("vacuous", "unbounded"):
                        ok = validate(inst, f"chain N={n} {wmode}", b, rows) or ok
                if ok:
                    done += 1
    # layered DAGs (all local)
    for widths in ((1, 2, 1), (2, 2), (1, 3, 1), (2, 2, 2), (2, 3, 2), (2, 2, 2, 2)):
        for pool in ([10, 20, 30], [10, 30]):
            done, tries = 0, 0
            while done < REPS and tries < 200:
                tries += 1
                for wmode in ("w1", "w4"):
                    inst = all_local(draw_dag_instance(widths, rng, pool=tuple(pool), wmode=wmode,
                                                       max_chains=12))
                    ok = False
                    for b in ("vacuous", "unbounded"):
                        ok = validate(inst, f"dag {widths} {wmode}", b, rows) or ok
                    if wmode == "w1" and ok:
                        done += 1


def raw_dp(inst):
    n = 1
    for e in range(len(inst.edges)):
        n *= count_ejlds(inst.data_edge(e))
    return n


def part_b(rows):
    rng = random.Random(SEED)
    for n in range(5, 9):
        for k in range(10):
            per = draw_chain(NONHARM, n, rng)
            if per is None:
                continue
            L = int(round(sum(set(per))))
            inst = local_instance(per, L)
            st = {}
            t0 = time.perf_counter()
            mins = minimal_certified(inst, stats=st, max_candidates=50_000)
            dt = time.perf_counter() - t0
            raw = raw_dp(inst)
            jobs = sum(inst.n_jobs(t) for t in range(len(inst.per)))
            row = dict(part="B", label=f"chain N={n}", per=list(per), L=L, hp=inst.hp, jobs=jobs,
                       edges=len(inst.edges), chains=1, raw_log10=math.log10(raw) if raw else None,
                       n_min=len(mins), candidates=st["candidates"], truncated=st["truncated"], t_alg=dt)
            rows.append(row)
            print(f"[B] chain N={n} per={per} L={L} hp={inst.hp} jobs={jobs}: raw=1e{row['raw_log10']:.1f} "
                  f"minimal={len(mins)} cand={st['candidates']}{' TRUNC' if st['truncated'] else ''} {dt:.2f}s",
                  flush=True)
    rng = random.Random(41)
    for widths in [(1, 3, 1), (2, 2, 2), (2, 3, 3, 2), (3, 3, 3, 3), (3, 4, 4, 3), (4, 4, 4, 4),
                   (3, 4, 4, 4, 3), (4, 5, 5, 4)]:
        for k in range(3):
            inst = all_local(draw_dag_instance(widths, rng, wmode="w1"))
            st = {}
            t0 = time.perf_counter()
            fac, pinned, total = minimal_certified_factored(inst, stats=st, max_candidates=50_000)
            dt = time.perf_counter() - t0
            raw = raw_dp(inst)
            jobs = sum(inst.n_jobs(t) for t in range(len(inst.per)))
            sizes = [len(f[2]) for f in fac]
            row = dict(part="B", label=f"dag {widths}", per=list(inst.per), hp=inst.hp, jobs=jobs,
                       edges=len(inst.edges), chains=len(inst.chains),
                       raw_log10=math.log10(raw) if raw else None, n_min=total,
                       n_min_log10=(math.log10(total) if total else None), components=len(fac),
                       factor_sizes=sizes, candidates=st["candidates"], truncated=st["truncated"], t_alg=dt)
            rows.append(row)
            print(f"[B] dag {widths} tasks={len(inst.per)} edges={row['edges']} chains={row['chains']} "
                  f"jobs={jobs} hp={inst.hp}: raw=1e{row['raw_log10']:.1f} components={len(fac)} "
                  f"factor sizes={sizes} product={total:.3g} cand={st['candidates']}"
                  f"{' TRUNC' if st['truncated'] else ''} {dt:.2f}s", flush=True)


def main():
    parts = PARTS
    out = OUT / "exp_antichain.json"
    rows = json.loads(out.read_text()) if out.exists() else []
    if "A" in parts:
        rows = [r for r in rows if r["part"] != "A"]
        part_a(rows)
        out.write_text(json.dumps(rows, indent=1))
        a = [r for r in rows if r["part"] == "A"]
        print(f"\nPart A: {len(a)} validations, mismatches = {sum(1 for r in a if not r['same'])}, "
              f"instances with cert_exact > cert = {sum(1 for r in a if r['cert_exact'] > r['cert'])}")
    if "B" in parts:
        rows = [r for r in rows if r["part"] != "B"]
        part_b(rows)
        out.write_text(json.dumps(rows, indent=1))
    print("done")


if __name__ == "__main__":
    main()
