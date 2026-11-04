"""Worked example for the table method on a TSN network (documentation: TSN_TABLE_EXAMPLE.md).

Platform   ECU1 --L1--> SW1 <--L2-- ECU2,   SW1 --L3--> SW2 --L4--> ECU3.
           One FIFO queue (given PCP) on each switch egress port: SW1->SW2 (L3) and SW2->ECU3 (L4).
Tasks      S (ECU1/CU1, T=10, C=2)   A (ECU1/CU1, T=20, C=4)   B (ECU2/CU2, T=10, C=1)
           F (ECU3/CU3, T=20, C=3)   H (ECU3/CU4, T=10, C=5)
Edges      S -> A local;  A -> F remote, frame f = 3 ms, route L1 L3 L4;  B -> H remote, frame g = 1 ms, route L2 L3 L4
Chains     S -> A -> F  (L = 25),   B -> H  (L = 25; what-if: 15)
Every producer job sends one frame.  One hyperperiod (40 ms) from t = 0.  Frames must be delivered within it.

The table has one row per compute job and per (frame, link): earliest start `est`, latest start `lst`.
"X before Y" is an arc (X, Y, w): start(Y) >= start(X) + w.  Adding a JLD adds an arc.  Two frames of different
flows in the same queue get an order only when the other order has become impossible; on TSN the order then
holds on every shared port (FIFO) and for the enqueue instants at the first shared port.

Run:  python tsn_table_example.py        (prints the trace)
      python tsn_table_example_figs.py   (writes figures/tsn_ex_*.png)
"""
from __future__ import annotations
import copy
import itertools
import math

HP = 40
TASKS = {
    "S": dict(T=10, C=2, cu="CU1", ecu="ECU1"),
    "A": dict(T=20, C=4, cu="CU1", ecu="ECU1"),
    "B": dict(T=10, C=1, cu="CU2", ecu="ECU2"),
    "F": dict(T=20, C=3, cu="CU3", ecu="ECU3"),
    "H": dict(T=10, C=5, cu="CU4", ecu="ECU3"),
}
EDGES = [
    dict(src="S", dst="A", kind="local"),
    dict(src="A", dst="F", kind="remote", flow="f", length=3, route=["L1", "L3", "L4"]),
    dict(src="B", dst="H", kind="remote", flow="g", length=1, route=["L2", "L3", "L4"]),
]
SWITCH_PORTS = ["L3", "L4"]                 # links whose sender is a switch: one FIFO queue each
FLOW = {e["flow"]: e for e in EDGES if e["kind"] == "remote"}


def n_jobs(t):
    return HP // TASKS[t]["T"]


def job(t, k):
    return f"{t}{k}"


def hop(flow, k, link):
    return f"{flow}{k}@{link}"


def frames():
    return [(fl, k) for fl, e in FLOW.items() for k in range(n_jobs(e["src"]))]


def fname(x):
    return f"{x[0]}{x[1]}"


# --------------------------------------------------------------------------------------------------
# the table
# --------------------------------------------------------------------------------------------------
class Table:
    def __init__(self):
        self.est, self.lst, self.dur, self.arcs = {}, {}, {}, []

    def copy(self):
        t = Table()
        t.est, t.lst, t.dur, t.arcs = dict(self.est), dict(self.lst), self.dur, list(self.arcs)
        return t

    def add(self, name, est, lst, dur):
        self.est[name], self.lst[name], self.dur[name] = est, lst, dur

    def arc(self, u, v, w):
        self.arcs.append((u, v, w))

    def propagate(self):
        """tighten est forward and lst backward along the arcs; False if some row gets est > lst."""
        for _ in range(4 * len(self.est) + 10):
            changed = False
            for u, v, w in self.arcs:
                if self.est[u] + w > self.est[v]:
                    self.est[v] = self.est[u] + w
                    changed = True
                if self.lst[v] - w < self.lst[u]:
                    self.lst[u] = self.lst[v] - w
                    changed = True
            if any(self.est[n] > self.lst[n] for n in self.est):
                return False
            if not changed:
                return True
        return False

    def empty_rows(self):
        return [n for n in self.est if self.est[n] > self.lst[n]]


def build_table():
    tb = Table()
    for t, p in TASKS.items():
        for k in range(n_jobs(t)):
            tb.add(job(t, k), k * p["T"], (k + 1) * p["T"] - p["C"], p["C"])
            if k:
                tb.arc(job(t, k - 1), job(t, k), p["C"])                      # same task, in order
    for fl, e in FLOW.items():
        L, route, src = e["length"], e["route"], e["src"]
        for k in range(n_jobs(src)):
            for i, link in enumerate(route):
                tb.add(hop(fl, k, link), 0, HP - L, L)                         # delivered within the hyperperiod
                if i == 0:
                    tb.arc(job(src, k), hop(fl, k, link), TASKS[src]["C"])    # frame follows its producer job
                else:
                    tb.arc(hop(fl, k, route[i - 1]), hop(fl, k, link), L)     # hop chain (store and forward)
                if k:
                    tb.arc(hop(fl, k - 1, link), hop(fl, k, link), L)         # same flow, in order on every link
    assert tb.propagate()
    return tb


# --------------------------------------------------------------------------------------------------
# JLDs
# --------------------------------------------------------------------------------------------------
def edge_of(src, dst):
    return next(e for e in EDGES if e["src"] == src and e["dst"] == dst)


def add_jld(tb, src, k, dst, l):
    """JLD (k, l): job l of dst uses data of job k of src or of a later job."""
    e = edge_of(src, dst)
    if e["kind"] == "local":
        tb.arc(job(src, k), job(dst, l), TASKS[src]["C"])
    else:
        tb.arc(hop(e["flow"], k, e["route"][-1]), job(dst, l), e["length"])
    return tb.propagate()


def candidates(tb, src, dst, l):
    """Follows in the CURRENT table: producer jobs of src that job l of dst may still read."""
    e = edge_of(src, dst)
    out = []
    for k in range(n_jobs(src)):
        if e["kind"] == "local":
            avail = tb.est[job(src, k)] + TASKS[src]["C"]
            if avail > tb.lst[job(dst, l)]:
                continue                                                      # cannot finish in time
            nxt = job(src, k + 1)                                             # surely overwritten? (strict rule)
            if nxt in tb.est and tb.lst[nxt] + TASKS[src]["C"] <= tb.est[job(dst, l)]:
                continue
        else:
            avail = tb.est[hop(e["flow"], k, e["route"][-1])] + e["length"]   # earliest arrival
            if avail > tb.lst[job(dst, l)]:
                continue
        out.append(k)
    return out


def threshold(sink_task, l, src_task, L):
    d = (l + 1) * TASKS[sink_task]["T"]
    return math.floor((d - L) / TASKS[src_task]["T"]) + 1


# --------------------------------------------------------------------------------------------------
# queues: which pairs of frames need an order
# --------------------------------------------------------------------------------------------------
def shared_ports(fx, fy):
    return [p for p in FLOW[fx]["route"] if p in FLOW[fy]["route"] and p in SWITCH_PORTS]


def queue_pairs(fifo=True):
    """pairs of frames of different flows that meet in a queue.
    TSN (fifo=True): ONE order for the whole shared path.  Plain network (fifo=False): one order per port."""
    out = []
    for (fx, kx), (fy, ky) in itertools.combinations(frames(), 2):
        if fx == fy:
            continue                                                          # same flow: fixed by index
        sh = shared_ports(fx, fy)
        if not sh:
            continue
        if fifo:
            out.append(((fx, kx), (fy, ky), tuple(sh)))
        else:
            out.extend(((fx, kx), (fy, ky), (p,)) for p in sh)
    return out


def order_arcs(x, y, ports, fifo=True):
    """arcs that say: frame x is ahead of frame y (on the given ports; with FIFO also in enqueue order)."""
    (fx, kx), (fy, ky) = x, y
    ex, ey = FLOW[fx], FLOW[fy]
    arcs = [(hop(fx, kx, p), hop(fy, ky, p), ex["length"]) for p in ports]    # transmission order on each port
    if fifo:
        p0 = ports[0]
        ix, iy = ex["route"].index(p0), ey["route"].index(p0)
        if ix > 0 and iy > 0:                                                 # x enters the queue no later than y
            arcs.append((hop(fx, kx, ex["route"][ix - 1]), hop(fy, ky, ey["route"][iy - 1]),
                         ex["length"] - ey["length"]))
    return arcs


def try_order(tb, x, y, ports, fifo=True):
    t = tb.copy()
    for a in order_arcs(x, y, ports, fifo):
        t.arc(*a)
    return t if t.propagate() else None


def simple_reason(tb, first, second, ports):
    """why `second` cannot be ahead of `first`: est(second) + len(second) > lst(first) on some shared port."""
    (f1, k1), (f2, k2) = first, second
    for p in ports:
        e2, l1 = tb.est[hop(f2, k2, p)], tb.lst[hop(f1, k1, p)]
        if e2 + FLOW[f2]["length"] > l1:
            return dict(port=p, est_second=e2, len_second=FLOW[f2]["length"], lst_first=l1)
    return dict(port=None)


def close_queues(tb, decided, log=None, fifo=True):
    """fix every pair whose other order has become impossible.  Returns (table, dead_pair or None)."""
    changed = True
    while changed:
        changed = False
        for x, y, ports in queue_pairs(fifo):
            if (x, y, ports) in decided:
                continue
            a, b = try_order(tb, x, y, ports, fifo), try_order(tb, y, x, ports, fifo)
            if a is None and b is None:
                return tb, (x, y, ports)
            if a is None or b is None:
                first, second = (y, x) if a is None else (x, y)
                why = simple_reason(tb, first, second, ports)
                decided[(x, y, ports)] = dict(first=first, second=second, **why)
                tb = b if a is None else a
                changed = True
                if log is not None:
                    log.append(dict(first=first, second=second, **why))
    return tb, None


# --------------------------------------------------------------------------------------------------
# construction for this example (sink to source, stalest producer that meets the demand)
# --------------------------------------------------------------------------------------------------
def construct(L2=25, verbose=True, fifo=True):
    P = print if verbose else (lambda *a, **k: None)
    state = dict(tb=build_table(), decided={})
    jlds, snaps = [], []

    def snap(title, log, pre=None):
        snaps.append(dict(title=title, tb=state["tb"].copy(), decided=copy.deepcopy(state["decided"]),
                          jlds=list(jlds), log=list(log), pre=pre))

    log = []
    state["tb"], dead = close_queues(state["tb"], state["decided"], log, fifo)
    snap("initial table", log)
    P("== initial: fixed pairs", [(fname(d["first"]), fname(d["second"]), d["port"]) for d in log])

    def add(src, k, dst, l, title):
        t = state["tb"].copy()
        ok = add_jld(t, src, k, dst, l)
        pre = t.copy()
        log, dec, dead = [], copy.deepcopy(state["decided"]), None
        if ok:
            t, dead = close_queues(t, dec, log, fifo)
        if not ok or dead:
            P(f"   JLD ({src}{k}, {dst}{l}) REJECTED:", "empty rows " + str(t.empty_rows()) if not ok
              else f"pair {fname(dead[0])}/{fname(dead[1])} has no possible order")
            return False, dict(pre=pre, dead=dead)
        state["tb"], state["decided"] = t, dec
        jlds.append((src, k, dst, l))
        snap(title, log, pre)
        P(f"   JLD ({src}{k}, {dst}{l}) added; newly fixed pairs:",
          [(fname(d["first"]), fname(d["second"]), d["port"]) for d in log])
        return True, None

    result = dict(ok=True)
    # ---- chain S -> A -> F ---------------------------------------------------------------------
    for l in range(n_jobs("F")):
        th = threshold("F", l, "S", 25)
        P(f"sink F{l}: threshold on S = {th}")
        if th <= 0:
            continue
        candA = candidates(state["tb"], "A", "F", l)
        P(f"   F{l} may read A jobs {candA}")
        for ka in candA:                                   # stalest A job that can still reach S >= th
            allS = candidates(state["tb"], "S", "A", ka)
            candS = [k for k in allS if k >= th]
            P(f"   A{ka} may read S jobs {allS} -> meeting the demand: {candS}")
            if not candS:
                continue
            ok, info = add("A", ka, "F", l, f"JLD (A{ka}, F{l})")
            if ok:
                candS = [k for k in candidates(state["tb"], "S", "A", ka) if k >= th]
                ok, info = add("S", candS[0], "A", ka, f"JLD (S{candS[0]}, A{ka})")
            if not ok:
                result = dict(ok=False, info=info)
            break
    # ---- chain B -> H --------------------------------------------------------------------------
    for l in range(n_jobs("H")):
        if not result["ok"]:
            break
        th = threshold("H", l, "B", L2)
        P(f"sink H{l}: threshold on B = {th}")
        if th <= 0:
            continue
        cand = candidates(state["tb"], "B", "H", l)
        P(f"   H{l} may read B jobs {cand}")
        good = [k for k in cand if k >= th]
        if not good:
            P(f"   no candidate meets the demand B >= {th}: DEAD END")
            result = dict(ok=False, info=dict(no_candidate=("H", l, th, cand)))
            break
        ok, info = add("B", good[0], "H", l, f"JLD (B{good[0]}, H{l})")
        if not ok:
            result = dict(ok=False, info=info)
            break
    return dict(tb=state["tb"], decided=state["decided"], jlds=jlds, snaps=snaps, result=result, fifo=fifo)


# --------------------------------------------------------------------------------------------------
# schedule: decide every remaining pair, then start = est
# --------------------------------------------------------------------------------------------------
def cu_pairs():
    out = []
    names = [(t, k) for t in TASKS for k in range(n_jobs(t))]
    for (t1, k1), (t2, k2) in itertools.combinations(names, 2):
        if t1 != t2 and TASKS[t1]["cu"] == TASKS[t2]["cu"]:
            out.append((job(t1, k1), job(t2, k2)))
    return out


def schedule(tb, decided, fifo=True):
    tb = tb.copy()
    open_q = [q for q in queue_pairs(fifo) if q not in decided]
    open_c = cu_pairs()
    choices = []
    while open_q or open_c:
        best = None
        for kind, pairs in (("q", open_q), ("c", open_c)):
            for pr in pairs:
                if kind == "q":
                    n0, n1 = hop(pr[0][0], pr[0][1], pr[2][0]), hop(pr[1][0], pr[1][1], pr[2][0])
                else:
                    n0, n1 = pr
                key = (min(tb.est[n0], tb.est[n1]), max(tb.est[n0], tb.est[n1]))
                if best is None or key < best[0]:
                    best = (key, kind, pr, n0, n1)
        _, kind, pr, n0, n1 = best
        first_is_0 = (tb.est[n0], tb.lst[n0], n0) <= (tb.est[n1], tb.lst[n1], n1)
        order = (pr[0], pr[1]) if first_is_0 else (pr[1], pr[0])
        for attempt in (order, order[::-1]):
            t = tb.copy()
            if kind == "q":
                for a in order_arcs(attempt[0], attempt[1], pr[2], fifo):
                    t.arc(*a)
            else:
                t.arc(attempt[0], attempt[1], tb.dur[attempt[0]])
            if t.propagate():
                tb = t
                choices.append((kind, attempt, pr[2] if kind == "q" else None))
                break
        else:
            raise RuntimeError(f"no order for {pr}")
        (open_q if kind == "q" else open_c).remove(pr)
    return tb, choices


def verify(tb, jlds, fifo=True):
    """independent check of the schedule start = est."""
    s = tb.est
    end = lambda n: s[n] + tb.dur[n]
    for t, p in TASKS.items():
        for k in range(n_jobs(t)):
            assert k * p["T"] <= s[job(t, k)] and end(job(t, k)) <= (k + 1) * p["T"], job(t, k)
    groups = {}
    for t, p in TASKS.items():
        for k in range(n_jobs(t)):
            groups.setdefault(p["cu"], []).append(job(t, k))
    for fl, k in frames():
        for link in FLOW[fl]["route"]:
            groups.setdefault(link, []).append(hop(fl, k, link))
    for res, ns in groups.items():                                            # one thing at a time per CU / link
        ns = sorted(ns, key=lambda n: s[n])
        for a, b in zip(ns, ns[1:]):
            assert end(a) <= s[b], (res, a, b)
    arrival = {}
    for fl, k in frames():
        r = FLOW[fl]["route"]
        assert s[hop(fl, k, r[0])] >= end(job(FLOW[fl]["src"], k))
        for i in range(1, len(r)):
            assert s[hop(fl, k, r[i])] >= end(hop(fl, k, r[i - 1]))
            arrival[(fl, k, r[i])] = end(hop(fl, k, r[i - 1]))
        arrival[(fl, k, "dst")] = end(hop(fl, k, r[-1]))
    ties, overtakes = [], []
    for p in SWITCH_PORTS:                                                    # FIFO: sent in order of arrival
        fs = sorted([f for f in frames() if p in FLOW[f[0]]["route"]], key=lambda f: s[hop(f[0], f[1], p)])
        for a, b in itertools.combinations(fs, 2):                            # a is sent before b
            aa, ab = arrival[(a[0], a[1], p)], arrival[(b[0], b[1], p)]
            if aa > ab:
                overtakes.append((p, fname(a), fname(b)))                    # a arrived later but was sent first
            if aa == ab:
                ties.append((p, fname(a), fname(b)))
    if fifo:
        assert not overtakes, overtakes
    for src, k, dst, l in jlds:
        e = edge_of(src, dst)
        ready = end(job(src, k)) if e["kind"] == "local" else arrival[(e["flow"], k, "dst")]
        assert s[job(dst, l)] >= ready, (src, k, dst, l)

    def read(src, dst, l):                                                    # what the job actually reads
        e = edge_of(src, dst)
        got = None
        for k in range(n_jobs(src)):
            ready = end(job(src, k)) if e["kind"] == "local" else arrival[(e["flow"], k, "dst")]
            if ready <= s[job(dst, l)]:
                got = k
        return got
    ages, reads = {}, {}
    for l in range(n_jobs("F")):
        a = read("A", "F", l)
        src = read("S", "A", a) if a is not None else None
        reads[f"F{l}"] = (a, src)
        ages[f"F{l}"] = None if src is None else end(job("F", l)) - s[job("S", src)]
    for l in range(n_jobs("H")):
        b = read("B", "H", l)
        reads[f"H{l}"] = b
        ages[f"H{l}"] = None if b is None else end(job("H", l)) - s[job("B", b)]
    return dict(arrival=arrival, ties=ties, overtakes=overtakes, ages=ages, reads=reads)


def run(L2=25, fifo=True, verbose=False):
    """construct + schedule + verify; returns everything the figures need."""
    res = construct(L2, verbose=verbose, fifo=fifo)
    if res["result"]["ok"]:
        res["sched"], res["choices"] = schedule(res["tb"], res["decided"], fifo)
        res["check"] = verify(res["sched"], res["jlds"], fifo)
    return res


if __name__ == "__main__":
    for L2, fifo in ((25, True), (15, True), (15, False)):
        print(f"\n################ L(B->H) = {L2},  {'TSN (FIFO queues)' if fifo else 'plain network (any order per port)'}")
        res = run(L2, fifo, verbose=True)
        print("JLDs:", [f"({s}{k}, {d}{l})" for s, k, d, l in res["jlds"]])
        if not res["result"]["ok"]:
            print("NO latency-safe JLD set:", list(res["result"]["info"].keys()))
            continue
        for (x, y, ports), dct in res["decided"].items():
            print(f"   {fname(dct['first'])} ahead of {fname(dct['second'])} on {'+'.join(ports)}"
                  f"   (other order fails on {dct['port']}: {dct.get('est_second')} + {dct.get('len_second')} > {dct.get('lst_first')})")
        print("   still open:", [(fname(x), fname(y), "+".join(pp)) for x, y, pp in queue_pairs(fifo)
                                 if (x, y, pp) not in res["decided"]])
        sch = res["sched"]
        print("   schedule choices:", [(k, (a if k == "c" else fname(a)), (b if k == "c" else fname(b)), pp)
                                       for k, (a, b), pp in res["choices"]])
        for n in sorted(sch.est, key=lambda n: (n.split("@")[-1] if "@" in n else n[0], sch.est[n])):
            print(f"      {n:8s} [{sch.est[n]:2d}, {sch.est[n] + sch.dur[n]:2d}]")
        print("   ties:", res["check"]["ties"], " overtakes:", res["check"]["overtakes"], " ages:", res["check"]["ages"])
