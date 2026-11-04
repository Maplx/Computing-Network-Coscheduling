#!/usr/bin/env python3
"""chains_from_dag.py -- cause-effect chains read off the task graph (user definition, 10-25 evening): start at every sink
task (no successor; in big3g: ctrl) and walk backward along every path until a task without predecessor; each path is
one chain.  The motion-compensation side inputs (imu / vvc -> the lidar tasks and vvc -> g_grid, SIDE_EDGES) are not
part of any chain (user decision: the chains are those of the drawn task graph, 38 in big3g; 86 with the side edges).
Data-age bound of a chain: the sum of the WCETs of its tasks plus the transmission times of its flows (one link),
rounded UP to the next multiple of 50 ms, plus a uniform margin (MARGIN_MS, default 0).

As a library:  dag_chains(edges, exclude=SIDE_EDGES) -> [(name, [tasks...])]   (edges = [(src, dst, ...)])
               bound_us(tasks, wcet_us, tx_us, margin_ms=MARGIN_MS) -> L in us
As a script:   chains_from_dag.py <tb.json> <out.json> [--margin=MS] [--with-side]   rewrites "chains" and "L" of a
               schedule JSON (the schedule itself is kept), e.g. to re-analyse an earlier run with these chains."""
import json, math, os, sys

PREFIX = {"g_lidarpre_top": "T", "dec_left": "L", "dec_right": "R", "imu": "I", "vvc": "V"}
SIDE_EDGES = {("imu", "g_lidarpre_top"), ("vvc", "g_lidarpre_top"), ("imu", "g_lidarpost_left"), ("vvc", "g_lidarpost_left"),
              ("imu", "g_lidarpost_right"), ("vvc", "g_lidarpost_right"), ("vvc", "g_grid")}
MARGIN_MS = int(os.environ.get("BIG3_MARGIN_MS", "0"))     # 10-26: uniform margin on top of the rounded bound


def dag_chains(edges, exclude=SIDE_EDGES):
    pred, succ, nodes = {}, {}, set()
    for e in edges:
        a, b = e[0], e[1]
        nodes |= {a, b}
        if (a, b) in exclude:
            continue
        pred.setdefault(b, []).append(a); succ.setdefault(a, []).append(b)
    paths = []

    def back(p):
        if not pred.get(p[-1]):
            paths.append(tuple(reversed(p))); return
        for a in sorted(pred[p[-1]]):
            back(p + [a])
    for s in sorted(n for n in nodes if not succ.get(n) and pred.get(n)):
        back([s])
    order = list(PREFIX)
    out, count = [], {}
    for p in sorted(paths, key=lambda p: (order.index(p[0]) if p[0] in order else len(order), p)):
        k = PREFIX.get(p[0], p[0][:1].upper())
        count[k] = count.get(k, 0) + 1
        out.append((f"{k}{count[k]:02d}", list(p)))
    return out


def bound_us(tasks, wcet_us, tx_us, margin_ms=None):
    """tasks: the chain; wcet_us[t]; tx_us = sum of the transmission times of the chain's flows (us)."""
    total = sum(wcet_us[t] for t in tasks) + tx_us
    return 50_000 * math.ceil(total / 50_000 - 1e-9) + 1000 * (MARGIN_MS if margin_ms is None else margin_ms)


if __name__ == "__main__":
    pj = json.load(open(sys.argv[1]))
    margin = int(next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--margin=")), MARGIN_MS))
    excl = set() if "--with-side" in sys.argv else SIDE_EDGES
    edges = [(f["src"], f["dst"], fn) for fn, f in pj["flows"].items()] + [(a, b, e) for e, (a, b) in pj["locals"].items()]
    name_of = {(a, b): n for a, b, n in edges}
    chains, L = [], {}
    for name, ts in dag_chains(edges, excl):
        es = [name_of[(a, b)] for a, b in zip(ts, ts[1:])]
        tx = sum(pj["flows"][e]["length"] for e in es if e in pj["flows"])
        L[name] = bound_us(ts, {t: pj["tasks"][t]["C"] for t in ts}, tx, margin)
        chains.append({"name": name, "tasks": ts, "edges": es, "L": L[name]})
    pj["chains"], pj["L"] = chains, L
    json.dump(pj, open(sys.argv[2], "w"), indent=1)
    print(f"{len(chains)} chains (margin {margin} ms) written to {sys.argv[2]}")
