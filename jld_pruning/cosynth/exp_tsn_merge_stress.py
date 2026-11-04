"""FIFO stress variant of exp_tsn_merge.py: instances built so that the queue order is what matters.

Differences from the random profile: every task has its own computing unit (no CU contention), all flows end
at E4 or E3 so they share up to three switch ports, frame lengths are very unequal (1 .. 6 ms), every consumer
job waits for the freshest frame it can (tight), 1 or 2 queues per port.

  python exp_tsn_merge_stress.py [N] [M] [procs]
"""
from __future__ import annotations
import json
import random
import sys
import time

import tsn_merge as M
from tsn_merge import Task, Flow, Instance
from exp_tsn_merge import ROUTES, HP, LEVELS, OUT, sample_jlds, summarize

PAIRS = [("E1", "E4")] * 3 + [("E2", "E4")] * 3 + [("E3", "E4")] * 2 + [("E1", "E3"), ("E2", "E3")]


def make_instance(rng, nflows, nq):
    for _ in range(300):
        tasks, flows = {}, {}
        for i in range(nflows):
            a, b = rng.choice(PAIRS)
            p = Task(f"P{i}", rng.choice([10, 20, 30]), rng.choice([1, 2]), f"CU_P{i}")
            c = Task(f"K{i}", rng.choice([10, 20, 30]), rng.choice([1, 2, 3, 4, 5]), f"CU_K{i}")
            tasks[p.name], tasks[c.name] = p, c
            flows[f"f{i}"] = Flow(f"f{i}", p.name, c.name, rng.choice([1, 1, 2, 4, 6]), ROUTES[(a, b)], rng.randrange(nq))
        util = {}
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
    rows = []
    for _ in range(msets):
        jl = sample_jlds(rng, inst, tb0, p_fresh)
        rec = dict(seed=seed, nq=nq, nflows=nflows, njld=len(jl))
        t = time.time()
        rec["tsn"] = M.exact(inst, jl, fifo=True)
        rec["plain"] = M.exact(inst, jl, fifo=False) if rec["tsn"] is False else True
        rec["t_exact"] = time.time() - t
        for name, opt in LEVELS.items():
            t = time.time()
            st = {}
            rec[name] = M.check(inst, jl, stats=st, **opt)
            rec["t_" + name] = time.time() - t
            if st.get("cap"):
                rec["cap"] = True
        rows.append(rec)
    return rows


if __name__ == "__main__":
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    Msets = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    procs = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    from multiprocessing import Pool
    results, allrows = {}, {}
    for nq in (1, 2):
        jobs = [(5000 * nq + i, 3 + i % 4, nq, Msets, 0.85) for i in range(N)]
        t0 = time.time()
        with Pool(procs) as pool:
            rows = [r for part in pool.map(work, jobs) for r in part]
        title = f"FIFO stress, {nq} queue(s) per switch port, 3-6 flows"
        results[title] = summarize(rows, title)
        allrows[title] = rows
        print(f"    ({time.time() - t0:.0f} s)")
    OUT.mkdir(exist_ok=True)
    (OUT / "exp_tsn_merge_stress.json").write_text(json.dumps(dict(summary=results, rows=allrows), indent=1))
    print("saved", OUT / "exp_tsn_merge_stress.json")
