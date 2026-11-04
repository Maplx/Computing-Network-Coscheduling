"""How much does each check catch?  Random multi-flow / multi-hop / multi-queue instances, exact referee.

  python exp_tsn_merge.py selftest             merge_dp against brute force
  python exp_tsn_merge.py anchor               the 09-30 counterexample through the referee and every check
  python exp_tsn_merge.py run [N] [M] [procs]  N instances per configuration, M JLD sets per instance

Platform (routes are given by hand, no routing):  E1, E2 -- S1 -- S2 -- S3 -- E4,   E3 on S2.
Flows mostly run towards E3 / E4, so several of them share S1>S2, S2>S3, S3>E4.  Frame lengths 1..4 ms,
periods 10 / 20 / 30 (hyperperiod 60), one computing unit per ECU, 1 to 3 queues per switch port.
A JLD set = for every consumer job one frame of its flow to wait for (from its Follows list).

For every JLD set:  truth on TSN (FIFO queues), truth on a plain network (any order per link), and the
verdict of every check.  A check may only say "not schedulable"; that must never contradict the truth.
"""
from __future__ import annotations
import itertools
import json
import random
import sys
import time
from pathlib import Path

import tsn_merge as M
from tsn_merge import Task, Flow, Instance, INF

OUT = Path(__file__).resolve().parent / "figures"

ROUTES = {
    ("E1", "E2"): ("E1>S1", "S1>E2"),
    ("E1", "E3"): ("E1>S1", "S1>S2", "S2>E3"),
    ("E1", "E4"): ("E1>S1", "S1>S2", "S2>S3", "S3>E4"),
    ("E2", "E1"): ("E2>S1", "S1>E1"),
    ("E2", "E3"): ("E2>S1", "S1>S2", "S2>E3"),
    ("E2", "E4"): ("E2>S1", "S1>S2", "S2>S3", "S3>E4"),
    ("E3", "E1"): ("E3>S2", "S2>S1", "S1>E1"),
    ("E3", "E2"): ("E3>S2", "S2>S1", "S1>E2"),
    ("E3", "E4"): ("E3>S2", "S2>S3", "S3>E4"),
    ("E4", "E1"): ("E4>S3", "S3>S2", "S2>S1", "S1>E1"),
    ("E4", "E2"): ("E4>S3", "S3>S2", "S2>S1", "S1>E2"),
    ("E4", "E3"): ("E4>S3", "S3>S2", "S2>E3"),
}
PAIRS = [("E1", "E4")] * 4 + [("E2", "E4")] * 4 + [("E3", "E4")] * 3 + [("E1", "E3")] * 3 + [("E2", "E3")] * 3 + \
        [("E1", "E2"), ("E4", "E1"), ("E3", "E1")]
HP = 60

LEVELS = {
    "T": dict(links=False, cus=False, fifo=False, pairs=False),
    "P": dict(links=False, cus=False, fifo=True, pairs=True),
    "Mlink": dict(links=True, cus=False, fifo=False, pairs=False),
    "Mlink+F": dict(links=True, cus=False, fifo=True, pairs=False),
    "M+F": dict(links=True, cus=True, fifo=True, pairs=False),
    "M+F+P": dict(links=True, cus=True, fifo=True, pairs=True),
}
LABEL = {
    "T": "table only (transmission time, no resource)",
    "P": "pairs of same-queue frames (what the worked example used)",
    "Mlink": "interleavings per link, link as a plain resource",
    "Mlink+F": "interleavings per link + FIFO along shared paths",
    "M+F": "interleavings per link and per CU + FIFO",
    "M+F+P": "all of the above",
}


def make_instance(rng, nflows, nq):
    for _ in range(200):
        tasks, flows = {}, {}
        for i in range(nflows):
            a, b = rng.choice(PAIRS)
            p = Task(f"P{i}", rng.choice([10, 20, 30]), rng.choice([1, 2, 3]), "CU_" + a)
            c = Task(f"K{i}", rng.choice([10, 20, 30]), rng.choice([1, 2, 3, 4]), "CU_" + b)
            tasks[p.name], tasks[c.name] = p, c
            flows[f"f{i}"] = Flow(f"f{i}", p.name, c.name, rng.choice([1, 2, 3, 4]), ROUTES[(a, b)], rng.randrange(nq))
        util = {}
        for t in tasks.values():
            util[t.cu] = util.get(t.cu, 0) + t.C / t.T
        for f in flows.values():
            for link in f.route:
                util[link] = util.get(link, 0) + f.length / tasks[f.src].T
        if max(util.values()) <= 0.8:
            sw = frozenset(l for f in flows.values() for l in f.route if l.startswith("S"))
            return Instance(HP, tasks, flows, sw)
    return None


def sample_jlds(rng, inst, tb0, p_fresh):
    out = []
    for fn, f in inst.flows.items():
        prev = 0
        for l in range(inst.n(f.dst)):
            cand = [k for k in M.candidates(inst, tb0, fn, l) if k >= prev]
            if not cand:
                continue
            k = cand[-1] if rng.random() < p_fresh else rng.choice(cand)
            out.append((fn, k, l))
            prev = k
    return out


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


def summarize(rows, title):
    rows = [r for r in rows if r["tsn"] is not None and r["plain"] is not None]
    n = len(rows)
    bad = [r for r in rows if r["tsn"] is False]
    plain_bad = [r for r in bad if r["plain"] is False]
    only = [r for r in bad if r["plain"] is True]
    print(f"\n=== {title}:  {n} JLD sets;  not schedulable on TSN {len(bad)} ({100 * len(bad) / max(n, 1):.0f}%);"
          f"  of these {len(plain_bad)} also fail on a plain network, {len(only)} fail only because of FIFO")
    print(f"    {'check':<58s} {'caught / not schedulable':>26s} {'caught / FIFO-only':>20s} {'wrong':>6s} {'ms':>7s}")
    out = {}
    for name in LEVELS:
        wrong = sum(1 for r in rows if r[name] is False and r["tsn"] is True)
        c = sum(1 for r in bad if r[name] is False)
        co = sum(1 for r in only if r[name] is False)
        ms = 1000 * sum(r["t_" + name] for r in rows) / max(n, 1)
        out[name] = dict(caught=c, bad=len(bad), caught_only=co, only=len(only), wrong=wrong, ms=ms)
        print(f"    {LABEL[name]:<58s} {c:>6d} / {len(bad):<5d} {100 * c / max(len(bad), 1):>5.0f}%"
              f"   {co:>5d} / {len(only):<5d} {100 * co / max(len(only), 1):>4.0f}%  {wrong:>5d} {ms:>7.1f}")
    print(f"    exact referee: {1000 * sum(r['t_exact'] for r in rows) / max(n, 1):.0f} ms per set;"
          f"  sets where a link/CU table hit the size cap: {sum(1 for r in rows if r.get('cap'))}")
    return dict(n=n, bad=len(bad), plain_bad=len(plain_bad), fifo_only=len(only), levels=out)


# --------------------------------------------------------------------------------------------------
def selftest(trials=3000, seed=1):
    rng = random.Random(seed)
    nfeas = 0
    for it in range(trials):
        k = rng.choice([2, 2, 3])
        chains, est, lst, dur = [], {}, {}, {}
        for c in range(k):
            ch = []
            t = 0
            for i in range(rng.choice([1, 2, 3])):
                x = f"c{c}_{i}"
                dur[x] = rng.choice([1, 2, 3])
                est[x] = t + rng.randrange(0, 4)
                lst[x] = est[x] + rng.randrange(0, 7)
                t = est[x] + 1
                ch.append(x)
            chains.append(ch)
        need = {}
        if rng.random() < 0.3:                                   # one required order across two streams
            c1, c2 = rng.sample(range(k), 2)
            x = rng.choice(chains[c1])
            need[x] = {c2: rng.randrange(1, len(chains[c2]) + 1)}
        labels = [c for c, ch in enumerate(chains) for _ in ch]
        best_e, best_l, before = {}, {}, {}
        feas = False
        for perm in set(itertools.permutations(labels)):
            pos = [0] * k
            order = []
            okp = True
            for c in perm:
                x = chains[c][pos[c]]
                nd = need.get(x)
                if nd and any(pos[c2] < r for c2, r in nd.items()):
                    okp = False
                    break
                order.append(x)
                pos[c] += 1
            if not okp:
                continue
            t, st = -INF, {}
            for x in order:
                s = max(est[x], t)
                if s > lst[x]:
                    okp = False
                    break
                st[x] = s
                t = s + dur[x]
            if not okp:
                continue
            feas = True
            tl, la = INF, {}
            for x in reversed(order):
                la[x] = min(lst[x], tl - dur[x])
                tl = la[x]
            for x in order:
                best_e[x] = min(best_e.get(x, INF), st[x])
                best_l[x] = max(best_l.get(x, -INF), la[x])
            for i, x in enumerate(order):
                for y in order[i + 1:]:
                    before[(x, y)] = True
        out = M.merge_dp(chains, est, lst, dur, need)
        assert (out is not None) == feas, (it, chains, est, lst, dur, need)
        if not feas:
            continue
        nfeas += 1
        earliest, latest, lo, hi = out
        for x in best_e:
            assert earliest[x] == best_e[x] and latest[x] == best_l[x], (it, x, earliest[x], best_e[x], latest[x], best_l[x])
        for c, ch in enumerate(chains):                          # forced orders: exactly those that hold always
            for x in ch:
                for c2, ch2 in enumerate(chains):
                    if c2 == c:
                        continue
                    for j, y in enumerate(ch2):
                        forced_xy = hi[x][c2] <= j
                        forced_yx = lo[x][c2] > j
                        assert forced_xy == ((y, x) not in before), (it, x, y)
                        assert forced_yx == ((x, y) not in before), (it, x, y)
    print(f"selftest OK: {trials} random resources, {nfeas} with a fitting interleaving; feasibility, exact earliest/"
          f"latest starts and the set of always-true orders all equal brute force")


def anchor():
    """The 09-30 counterexample: schedulable on a plain network, not on TSN (one FIFO queue at SW1)."""
    tasks = {t.name: t for t in [Task("A", 10, 1, "CU1"), Task("C", 10, 3, "CU1"),
                                 Task("B", 10, 1, "CU2"), Task("D", 10, 3, "CU2")]}
    route = ("E1>S1", "S1>E2")
    flows = {"f": Flow("f", "A", "B", 3, route, 0), "g": Flow("g", "C", "D", 1, route, 0)}
    inst = Instance(10, tasks, flows, frozenset({"S1>E2"}))
    jl = [("f", 0, 0), ("g", 0, 0)]
    tsn, plain = M.exact(inst, jl, fifo=True), M.exact(inst, jl, fifo=False)
    print(f"referee: TSN {tsn}, plain network {plain}")
    assert tsn is False and plain is True
    got = {name: M.check(inst, jl, **opt) for name, opt in LEVELS.items()}
    for name, v in got.items():
        print(f"    {LABEL[name]:<58s} {'not rejected' if v else 'rejected'}")
    assert got["Mlink"] is True and got["Mlink+F"] is False and got["M+F+P"] is False


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "selftest"
    if mode == "selftest":
        selftest()
    elif mode == "anchor":
        anchor()
    else:
        N = int(sys.argv[2]) if len(sys.argv) > 2 else 20
        Msets = int(sys.argv[3]) if len(sys.argv) > 3 else 10
        procs = int(sys.argv[4]) if len(sys.argv) > 4 else 6
        from multiprocessing import Pool
        results = {}
        allrows = {}
        for nq in (1, 2, 3):
            jobs = [(1000 * nq + i, 4 + i % 3, nq, Msets, 0.6) for i in range(N)]
            t0 = time.time()
            with Pool(procs) as pool:
                rows = [r for part in pool.map(work, jobs) for r in part]
            title = f"{nq} queue(s) per switch port, 4-6 flows"
            results[title] = summarize(rows, title)
            allrows[title] = rows
            print(f"    ({time.time() - t0:.0f} s)")
        OUT.mkdir(exist_ok=True)
        (OUT / "exp_tsn_merge.json").write_text(json.dumps(dict(summary=results, rows=allrows), indent=1))
        print("saved", OUT / "exp_tsn_merge.json")
