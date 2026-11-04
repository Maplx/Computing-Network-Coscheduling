"""Scaling probe for exp_tsn_merge.py: more flows per instance (8 / 10 / 12), 2 queues per port.

  python exp_tsn_merge_scale.py [N] [M] [procs]
"""
from __future__ import annotations
import json
import random
import sys
import time

import tsn_merge as M
from tsn_merge import Task, Flow, Instance
from exp_tsn_merge import ROUTES, HP, LEVELS, OUT, PAIRS, sample_jlds, summarize

USE = ["P", "Mlink+F", "M+F", "M+F+P"]


def make_instance(rng, nflows, nq):
    for _ in range(500):
        tasks, flows = {}, {}
        for i in range(nflows):
            a, b = rng.choice(PAIRS)
            p = Task(f"P{i}", rng.choice([10, 20, 30, 60]), rng.choice([1, 2]), "CU_" + a)
            c = Task(f"K{i}", rng.choice([10, 20, 30, 60]), rng.choice([1, 2, 3]), "CU_" + b)
            tasks[p.name], tasks[c.name] = p, c
            flows[f"f{i}"] = Flow(f"f{i}", p.name, c.name, rng.choice([1, 1, 2, 3]), ROUTES[(a, b)], rng.randrange(nq))
        util = {}
        for t in tasks.values():
            util[t.cu] = util.get(t.cu, 0) + t.C / t.T
        for f in flows.values():
            for link in f.route:
                util[link] = util.get(link, 0) + f.length / tasks[f.src].T
        if max(util.values()) <= 0.85:
            sw = frozenset(l for f in flows.values() for l in f.route if l.startswith("S"))
            return Instance(HP, tasks, flows, sw)
    return None


def work(args):
    seed, nflows, nq, msets, p_fresh = args
    rng = random.Random(seed)
    inst = make_instance(rng, nflows, nq)
    if inst is None:
        return []
    tb0, ok = M.build(inst, [])
    if not ok:
        return []
    nrows = len(tb0.est)
    rows = []
    for _ in range(msets):
        jl = sample_jlds(rng, inst, tb0, p_fresh)
        rec = dict(seed=seed, nq=nq, nflows=nflows, njld=len(jl), nrows=nrows)
        t = time.time()
        rec["tsn"] = M.exact(inst, jl, fifo=True, time_limit=30)
        rec["plain"] = M.exact(inst, jl, fifo=False, time_limit=30) if rec["tsn"] is False else True
        rec["t_exact"] = time.time() - t
        for name, opt in LEVELS.items():
            if name not in USE:
                rec[name], rec["t_" + name] = True, 0.0
                continue
            t = time.time()
            st = {}
            rec[name] = M.check(inst, jl, stats=st, **opt)
            rec["t_" + name] = time.time() - t
            if st.get("cap"):
                rec["cap"] = True
        rows.append(rec)
    return rows


if __name__ == "__main__":
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    Msets = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    procs = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    from multiprocessing import Pool
    results, allrows = {}, {}
    for nflows in (8, 10, 12):
        jobs = [(9000 * nflows + i, nflows, 2, Msets, 0.6) for i in range(N)]
        t0 = time.time()
        with Pool(procs) as pool:
            rows = [r for part in pool.map(work, jobs) for r in part]
        und = sum(1 for r in rows if r["tsn"] is None or r["plain"] is None)
        title = f"{nflows} flows, 2 queues per switch port"
        results[title] = summarize(rows, title)
        allrows[title] = rows
        if rows:
            print(f"    rows per instance (jobs + frames on links): {sum(r['nrows'] for r in rows) / len(rows):.0f};"
                  f"  referee undecided within 30 s: {und};  slowest referee call {max(r['t_exact'] for r in rows):.1f} s;"
                  f"  slowest full check {1000 * max(r['t_M+F+P'] for r in rows):.0f} ms")
        print(f"    ({time.time() - t0:.0f} s)")
    (OUT / "exp_tsn_merge_scale.json").write_text(json.dumps(dict(summary=results, rows=allrows), indent=1))
    print("saved", OUT / "exp_tsn_merge_scale.json")
