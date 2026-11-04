#!/usr/bin/env python3
"""read_pattern.py <tb.json> [--all]
For every edge (local and flow) of a BIG3 table: how many NEW producer messages each consumer job finds, i.e. the number of
producer jobs whose output became available between the consumer's previous start and its own start (cyclic over the
hyperperiod).  An event-driven consumer (twist2accel, occupancy grid, ...) publishes only on new input, so a job with 0 new
messages publishes nothing (TBBIG3_25..27: t2a.1 at 50 ms runs before sf.1 at 52 ms -> t2a flows 41.5 %).
Availability = producer finish (local) or the last hop's end (flow).  Prints the edges where some consumer job gets 0 although
the producer is at least as fast as the consumer (--all: every edge)."""
import json, sys

pj = json.load(open(sys.argv[1]))
S, T = pj["sched_us"], pj["tasks"]
H = max(t["T"] for t in T.values())
for t in T.values():
    assert H % t["T"] == 0
show_all = "--all" in sys.argv


def avail_local(src, k):
    return S[f"{src}.{k}"] + T[src]["C"]


def avail_flow(f, k):
    last = pj["flows"][f]["route"][-1]
    return S[f"{f}.{k}@{last}"] + pj["flows"][f]["length"]


edges = [(e, a, b, "local") for e, (a, b) in pj["locals"].items()] + \
        [(f, d["src"], d["dst"], "flow") for f, d in pj["flows"].items()]
bad = 0
for e, src, dst, kind in edges:
    np_, nc = H // T[src]["T"], H // T[dst]["T"]
    av = sorted((avail_local(src, k) if kind == "local" else avail_flow(e, k)) % H for k in range(np_))
    st = [S[f"{dst}.{l}"] for l in range(nc)]
    news = []
    for l in range(nc):
        lo, hi = st[l - 1] if l else st[-1] - H, st[l]     # (previous start, this start]
        news.append(sum(1 for a in av for sh in (-H, 0) if lo < a + sh <= hi))
    zero = news.count(0)
    if show_all or (zero and T[src]["T"] <= T[dst]["T"]):
        bad += bool(zero and T[src]["T"] <= T[dst]["T"])
        print(f"{e:24s} {kind:5s} {src}({T[src]['T']//1000}) -> {dst}({T[dst]['T']//1000})  new msgs per consumer job {news}")
print(f"{bad} edge(s) where a consumer job finds no new message although the producer is at least as fast")
# 10-25 (TBBIG3_33): tt_load takes new messages during the WHOLE job, so a producer that may publish inside a consumer job
# [start, start + WCET] makes the read racy (occ_obs at 1 ms inside occ_grid's 0-20 ms job -> exact-time sync drops stamps).
# Publish window: local = [producer start, producer start + WCET]; flow = [last hop end (+DDS_RX), + GUARD].
races = 0
for e, src, dst, kind in edges:
    np_, nc = H // T[src]["T"], H // T[dst]["T"]
    if kind == "local":
        pub = [(S[f"{src}.{k}"], S[f"{src}.{k}"] + T[src]["C"]) for k in range(np_)]
    else:
        f = pj["flows"][e]; last = f["route"][-1]
        pub = [(S[f"{e}.{k}@{last}"] + f["length"], S[f"{e}.{k}@{last}"] + f["length"] + 1000) for k in range(np_)]
    hits = []
    for l in range(nc):
        a, b = S[f"{dst}.{l}"], S[f"{dst}.{l}"] + T[dst]["C"]
        for p0, p1 in pub:
            for sh in (-H, 0, H):
                if p0 + sh < b and p1 + sh > a:
                    hits.append(l)
    if hits:
        races += 1
        if "--races" in sys.argv:
            print(f"race {e:24s} {src} -> {dst}: consumer jobs {sorted(set(hits))} may see a new value mid-job")
print(f"{races} edge(s) where a producer may publish inside a consumer job (--races to list)")
