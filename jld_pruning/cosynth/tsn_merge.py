"""General check: can a set of JLDs be scheduled on a TSN platform?  (necessary conditions, never exact in general)

Platform   ECUs with computing units, switches, directed links.  A link whose sender is a switch has FIFO
           queues: one per PCP value.  Routes, frame lengths and PCPs are given.
Workload   periodic tasks (one hyperperiod from t = 0), remote edges = flows (every producer job sends one
           frame, a frame occupies each link of its route for `length`, store and forward).

Everything is a table of rows (compute job, or frame on a link) with an earliest and a latest start, plus
"X before Y" arcs.  Three kinds of reasoning tighten the table; an empty row means: not schedulable.

  T  table      : arcs only (same task in order, frame follows its producer job, hop by hop, same flow in
                  order on every link, JLD = consumer after the frame has arrived).
  P  pairs      : two frames of different flows in the same queue: try both orders, fix the only possible one.
  M  merge      : a resource (a link, or a computing unit) is shared by several ordered streams (flows, or
                  tasks).  Which interleavings of the streams fit?  A table over "how many frames of each
                  stream are already sent" answers that EXACTLY for one resource, for any number of frames,
                  any frame lengths, any number of queues.  It returns tighter earliest/latest starts and
                  every order that holds in all interleavings.
  F  FIFO       : frames in the same queue keep their order along the whole shared path and enter the first
                  shared port in that order.  So an order forced on one port is imposed on all shared ports.

`exact()` is the referee: a CP-SAT model of the same constraints (optionally without FIFO).
"""
from __future__ import annotations
import itertools
from collections import deque
from dataclasses import dataclass, field

INF = 10 ** 9


@dataclass(frozen=True)
class Task:
    name: str
    T: int
    C: int
    cu: str


@dataclass(frozen=True)
class Flow:
    name: str
    src: str            # producer task
    dst: str            # consumer task
    length: int         # transmission time on every link
    route: tuple        # links
    queue: int          # PCP -> queue at every switch port
    hop: int = 0        # BIG3: forwarding delay between consecutive hops of a multi-frame message (one frame's wire time
                        # + switch processing: the switches forward frame by frame); 0 = whole message (store-and-forward)


@dataclass
class Instance:
    hp: int
    tasks: dict
    flows: dict
    switch_links: frozenset
    locals: dict = field(default_factory=dict)   # name -> (producer task, consumer task) on the same ECU

    def n(self, t):
        return self.hp // self.tasks[t].T

    def nf(self, f):
        return self.n(self.flows[f].src)


def job(t, k):
    return f"{t}.{k}"


def hop(f, k, link):
    return f"{f}.{k}@{link}"


# Rule 1 state cap used by Checker._run (None = the merge_dp default: 2e7 dense states with numba, 4e5 per layer in
# Python).  A resource whose table exceeds the cap is skipped (counted in stats["cap"]); the Check stays a necessary
# condition, it only prunes less.  11-02: made a module knob so the simulation can bound the Rule 1 cost.
RULE1_CAP = None


# --------------------------------------------------------------------------------------------------
# table
# --------------------------------------------------------------------------------------------------
class Table:
    def __init__(self):
        self.est, self.lst, self.dur, self.out, self.inn = {}, {}, {}, {}, {}

    def add(self, n, est, lst, dur):
        self.est[n], self.lst[n], self.dur[n] = est, lst, dur
        self.out[n], self.inn[n] = [], []

    def arc(self, u, v, w):
        self.out[u].append((v, w))
        self.inn[v].append((u, w))

    def _relax(self, est, lst, xo, xi, seeds):
        q = deque(seeds)
        inq = set(seeds)
        while q:
            u = q.popleft()
            inq.discard(u)
            eu, lu = est[u], lst[u]
            if eu > lu:
                return False
            for v, w in itertools.chain(self.out[u], xo.get(u, ())):
                if eu + w > est[v]:
                    est[v] = eu + w
                    if est[v] > lst[v]:
                        return False
                    if v not in inq:
                        q.append(v)
                        inq.add(v)
            for p, w in itertools.chain(self.inn[u], xi.get(u, ())):
                if lu - w < lst[p]:
                    lst[p] = lu - w
                    if est[p] > lst[p]:
                        return False
                    if p not in inq:
                        q.append(p)
                        inq.add(p)
        return True

    def propagate(self, seeds=None):
        return self._relax(self.est, self.lst, {}, {}, list(self.est) if seeds is None else list(seeds))

    def trial(self, arcs):
        """bounds after adding the arcs, or None if a row becomes empty.  The table is not changed."""
        est, lst, xo, xi = dict(self.est), dict(self.lst), {}, {}
        for u, v, w in arcs:
            xo.setdefault(u, []).append((v, w))
            xi.setdefault(v, []).append((u, w))
        ok = self._relax(est, lst, xo, xi, [n for a in arcs for n in a[:2]])
        return (est, lst) if ok else None

    def commit(self, arcs):
        for a in arcs:
            self.arc(*a)
        return self.propagate([n for a in arcs for n in a[:2]])

    def copy(self):
        t = Table()
        t.est, t.lst, t.dur = dict(self.est), dict(self.lst), self.dur
        t.out = {n: list(v) for n, v in self.out.items()}
        t.inn = {n: list(v) for n, v in self.inn.items()}
        return t


def jld_arc(inst, name, k, l):
    """JLD (k, l) on an edge: job l of the consumer starts after the data of job k of the producer is there."""
    if name in inst.flows:
        f = inst.flows[name]
        return (hop(name, k, f.route[-1]), job(f.dst, l), f.length)
    src, dst = inst.locals[name]
    return (job(src, k), job(dst, l), inst.tasks[src].C)


def build(inst: Instance, jlds):
    """jlds: iterable of (edge, k, l): job l of the consumer uses the data of producer job k or of a later one.
    edge = name of a flow (remote edge) or of a local edge."""
    tb = Table()
    for t in inst.tasks.values():
        for k in range(inst.n(t.name)):
            tb.add(job(t.name, k), k * t.T, (k + 1) * t.T - t.C, t.C)
            if k:
                tb.arc(job(t.name, k - 1), job(t.name, k), t.C)
    for f in inst.flows.values():
        cs = inst.tasks[f.src].C
        for k in range(inst.nf(f.name)):
            for i, link in enumerate(f.route):
                tb.add(hop(f.name, k, link), 0, inst.hp - f.length, f.length)
                if i == 0:
                    tb.arc(job(f.src, k), hop(f.name, k, link), cs)
                else:
                    tb.arc(hop(f.name, k, f.route[i - 1]), hop(f.name, k, link), f.hop or f.length)
                if k:
                    tb.arc(hop(f.name, k - 1, link), hop(f.name, k, link), f.length)
    for name, k, l in jlds:
        tb.arc(*jld_arc(inst, name, k, l))
    return tb, tb.propagate()


def candidates(inst, tb, fn, l):
    """Follows: producer jobs whose data job l of the consumer can wait for (pairwise, no other requirement)."""
    if fn in inst.locals:
        src, dst = inst.locals[fn]
        return [k for k in range(inst.n(src)) if tb.est[job(src, k)] + inst.tasks[src].C <= tb.lst[job(dst, l)]]
    f = inst.flows[fn]
    last = f.route[-1]
    return [k for k in range(inst.nf(fn)) if tb.est[hop(fn, k, last)] + f.length <= tb.lst[job(f.dst, l)]]


# --------------------------------------------------------------------------------------------------
# resources and same-queue coupling
# --------------------------------------------------------------------------------------------------
def resources(inst):
    """resource -> list of ordered streams (each stream = rows in their fixed order)."""
    res = {}
    for t in inst.tasks.values():
        res.setdefault(("cu", t.cu), []).append([job(t.name, k) for k in range(inst.n(t.name))])
    for f in inst.flows.values():
        for link in f.route:
            res.setdefault(("link", link), []).append([hop(f.name, k, link) for k in range(inst.nf(f.name))])
    return res


def coupled(inst):
    """pairs of flows that share a queue: (f, g, shared switch links in route order, previous link of f, of g)."""
    out = []
    for f, g in itertools.combinations(inst.flows.values(), 2):
        if f.queue != g.queue:
            continue
        sh = [p for p in f.route if p in g.route and p in inst.switch_links]
        if not sh:
            continue
        i0, j0 = f.route.index(sh[0]), g.route.index(sh[0])
        assert list(f.route[i0:i0 + len(sh)]) == sh and list(g.route[j0:j0 + len(sh)]) == sh, "shared path must be contiguous"
        out.append((f, g, tuple(sh), f.route[i0 - 1], g.route[j0 - 1]))
    return out


def order_arcs(f, kf, g, kg, shared, pf, pg, fifo=True):
    """frame (f, kf) ahead of frame (g, kg): on every shared port, and (FIFO) not later into the first queue."""
    arcs = [(hop(f.name, kf, p), hop(g.name, kg, p), f.length) for p in shared]
    if fifo:
        # the frame ahead enters the first shared queue strictly earlier (a tie is not an order the hardware keeps)
        arcs.append((hop(f.name, kf, pf), hop(g.name, kg, pg), f.length - g.length + 1))
    return arcs


# --------------------------------------------------------------------------------------------------
# M: all interleavings of the streams on one resource
# --------------------------------------------------------------------------------------------------
def merge_dp_py(chains, est, lst, dur, need, cap=400_000):
    """chains: ordered streams sharing one resource.  need[x] = {stream: how many of its rows must precede x}.
    Returns None (no interleaving fits), 'cap', or (earliest, latest, lo, hi):
      earliest[x] / latest[x] : exact earliest / latest start of x over all interleavings that fit
      lo[x][c] / hi[x][c]     : fewest / most rows of stream c already sent when x is sent."""
    k = len(chains)
    n = [len(c) for c in chains]
    total = sum(n)
    start = (0,) * k
    fwd = [{start: -INF}]
    for _ in range(total):
        nxt = {}
        for s, t in fwd[-1].items():
            dead = False
            for c in range(k):
                if s[c] < n[c] and lst[chains[c][s[c]]] < t:
                    dead = True
                    break
            if dead:
                continue
            for c in range(k):
                i = s[c]
                if i >= n[c]:
                    continue
                x = chains[c][i]
                nd = need.get(x)
                if nd and any(s[c2] < r for c2, r in nd.items()):
                    continue
                st = est[x] if est[x] > t else t
                if st > lst[x]:
                    continue
                s2 = s[:c] + (i + 1,) + s[c + 1:]
                e = st + dur[x]
                if e < nxt.get(s2, INF):
                    nxt[s2] = e
        if not nxt:
            return None
        if len(nxt) > cap:
            return "cap"
        fwd.append(nxt)
    final = tuple(n)
    if final not in fwd[-1]:
        return None
    bwd = [None] * (total + 1)
    bwd[total] = {final: INF}
    earliest, latest, lo, hi = {}, {}, {}, {}
    for step in range(total - 1, -1, -1):
        B = {}
        nb = bwd[step + 1]
        for s, t in fwd[step].items():
            best = -INF
            for c in range(k):
                i = s[c]
                if i >= n[c]:
                    continue
                x = chains[c][i]
                nd = need.get(x)
                if nd and any(s[c2] < r for c2, r in nd.items()):
                    continue
                s2 = s[:c] + (i + 1,) + s[c + 1:]
                b2 = nb.get(s2)
                if b2 is None or est[x] + dur[x] > b2:
                    continue
                cand = lst[x] if lst[x] < b2 - dur[x] else b2 - dur[x]
                if cand > best:
                    best = cand
                if t <= cand:                                    # this step is part of an interleaving that fits
                    e = est[x] if est[x] > t else t
                    if e < earliest.get(x, INF):
                        earliest[x] = e
                    if cand > latest.get(x, -INF):
                        latest[x] = cand
                    a, b = lo.get(x), hi.get(x)
                    if a is None:
                        lo[x], hi[x] = list(s), list(s)
                    else:
                        for c2 in range(k):
                            if s[c2] < a[c2]:
                                a[c2] = s[c2]
                            if s[c2] > b[c2]:
                                b[c2] = s[c2]
            if best > -INF:
                B[s] = best
        bwd[step] = B
    if start not in bwd[0]:
        return None
    return earliest, latest, lo, hi


# 10-30: the numba version (tsn_merge_nb.py, same outputs, verified) is the default; TSN_MERGE_PY=1 keeps the Python one
import os as _os
if _os.environ.get("TSN_MERGE_PY"):
    merge_dp = merge_dp_py
else:
    try:
        from tsn_merge_nb import merge_dp as _merge_dp_nb

        def merge_dp(chains, est, lst, dur, need, cap=None):
            return _merge_dp_nb(chains, est, lst, dur, need) if cap is None else _merge_dp_nb(chains, est, lst, dur, need, cap)
    except ImportError:          # numba not installed
        merge_dp = merge_dp_py


# --------------------------------------------------------------------------------------------------
# the check
# --------------------------------------------------------------------------------------------------
def _split(row):
    name, link = row.split("@")
    fn, k = name.rsplit(".", 1)
    return fn, int(k), link


class Checker:
    """The table plus everything concluded so far.  add_jld() adds one JLD, run() draws every conclusion the
    rules give.  Both return False as soon as the JLDs added so far are certainly not schedulable; True only
    means "not rejected".  trace: optional list, one tuple per reasoning step, each with the table at that moment."""

    def __init__(self, inst, links=True, cus=True, fifo=True, pairs=False, stats=None, trace=None):
        self.inst, self.links, self.cus, self.fifo, self.pairs = inst, links, cus, fifo, pairs
        self.stats, self.trace = stats, trace
        self.tb, self.ok = build(inst, [])
        self.res = resources(inst)
        self.where = {}                              # row -> (resource, stream index, position)
        for r, chains in self.res.items():
            for c, ch in enumerate(chains):
                for i, x in enumerate(ch):
                    self.where[x] = (r, c, i)
        self.cpl = coupled(inst) if fifo else []
        self.cmap = {(f.name, g.name): (f, g, sh, pf, pg) for f, g, sh, pf, pg in self.cpl}
        self.need = {r: {} for r in self.res}        # need[r][x] = {stream: rows that must precede x}
        self.decided = set()                         # (row a, row b): a before b on their common resource
        self.seen = {}
        self.jlds = []
        self.log("start")
        if not self.ok:
            self.log("reject", "table")

    def log(self, *ev):
        if self.trace is not None:
            self.trace.append(ev + (dict(self.tb.est), dict(self.tb.lst)))

    def copy(self, trace=None):
        c = type(self).__new__(type(self))      # keep the subclass (a TableChecker copy must stay a TableChecker)
        c.__dict__.update(self.__dict__)
        c.tb = self.tb.copy()
        c.need = {r: {x: dict(d) for x, d in m.items()} for r, m in self.need.items()}
        c.decided, c.seen, c.jlds, c.trace = set(self.decided), dict(self.seen), list(self.jlds), trace
        return c

    def add_jld(self, name, k, l):
        self.jlds.append((name, k, l))
        if self.ok:
            self.ok = self.tb.commit([jld_arc(self.inst, name, k, l)])
            self.log("jld", name, k, l, self.ok)
            if not self.ok:
                self.log("reject", "table")
        return self.ok

    def _note(self, a, b):
        if (a, b) in self.decided:
            return
        self.decided.add((a, b))
        r, ca, ia = self.where[a]
        d = self.need[r].setdefault(b, {})
        if d.get(ca, 0) < ia + 1:
            d[ca] = ia + 1

    def _impose(self, a, b):
        """a before b (both rows of one resource).  Returns False if that empties a row."""
        r = self.where[a][0]
        arcs = [(a, b, self.tb.dur[a])]
        rows = [(a, b)]
        if r[0] == "link" and self.fifo and r[1] in self.inst.switch_links:
            fa, ka, _ = _split(a)
            fb, kb, _ = _split(b)
            key = (fa, fb) if (fa, fb) in self.cmap else (fb, fa) if (fb, fa) in self.cmap else None
            if key:
                f, g, sh, pf, pg = self.cmap[key]
                if key[0] == fa:
                    arcs = order_arcs(f, ka, g, kb, sh, pf, pg)
                else:
                    arcs = order_arcs(g, ka, f, kb, sh, pg, pf)
                rows = [(hop(fa, ka, p), hop(fb, kb, p)) for p in sh]
        for x, y in rows:
            self._note(x, y)
        ok = self.tb.commit(arcs)
        self.log("order", a, b, tuple(arcs), ok)
        return ok

    def run(self):
        if self.ok:
            self.ok = self._run()
        return self.ok

    def _run(self):
        inst, tb, decided, need, seen = self.inst, self.tb, self.decided, self.need, self.seen
        log, impose = self.log, self._impose
        while True:
            changed = False
            # ---- F: a frame that surely enters the queue first is ahead ---------------------------------
            for f, g, sh, pf, pg in self.cpl:
                p0 = sh[0]
                for kf in range(inst.nf(f.name)):
                    af = hop(f.name, kf, pf)
                    for kg in range(inst.nf(g.name)):
                        ag = hop(g.name, kg, pg)
                        x, y = hop(f.name, kf, p0), hop(g.name, kg, p0)
                        if (x, y) in decided or (y, x) in decided:
                            continue
                        if tb.lst[af] + f.length < tb.est[ag] + g.length:      # f surely arrives first
                            log("first", x, y)
                            if not impose(x, y):
                                return False
                            changed = True
                        elif tb.lst[ag] + g.length < tb.est[af] + f.length:
                            log("first", y, x)
                            if not impose(y, x):
                                return False
                            changed = True
            # ---- M: interleavings on every resource -----------------------------------------------------
            for r, chains in self.res.items():
                if (r[0] == "link" and not self.links) or (r[0] == "cu" and not self.cus) or len(chains) < 2:
                    continue
                rows = [x for ch in chains for x in ch]
                sig = (tuple(tb.est[x] for x in rows), tuple(tb.lst[x] for x in rows),
                       tuple(sorted((x, tuple(sorted(d.items()))) for x, d in need[r].items())))
                if seen.get(r) == sig:
                    continue
                kw = {} if RULE1_CAP is None else {"cap": RULE1_CAP}
                out = merge_dp(chains, tb.est, tb.lst, tb.dur, need[r], **kw)
                if out is None:
                    log("reject", "no interleaving", r)
                    return False
                if out == "cap":
                    if self.stats is not None:
                        self.stats["cap"] = self.stats.get("cap", 0) + 1
                    seen[r] = sig
                    continue
                earliest, latest, lo, hi = out
                touched = []
                for x in rows:
                    if earliest[x] > tb.est[x] or latest[x] < tb.lst[x]:
                        log("tighten", r, x, (tb.est[x], tb.lst[x]), (max(earliest[x], tb.est[x]), min(latest[x], tb.lst[x])))
                    if earliest[x] > tb.est[x]:
                        tb.est[x] = earliest[x]
                        touched.append(x)
                    if latest[x] < tb.lst[x]:
                        tb.lst[x] = latest[x]
                        touched.append(x)
                # the result is stable under its own tightening; anything that changes later triggers a rerun
                seen[r] = (tuple(tb.est[x] for x in rows), tuple(tb.lst[x] for x in rows),
                           tuple(sorted((x, tuple(sorted(d.items()))) for x, d in need[r].items())))
                if touched:
                    changed = True
                    if not tb.propagate(touched):
                        log("reject", "empty row after", r)
                        return False
                forced = []
                for c, ch in enumerate(chains):
                    for x in ch:
                        for c2, ch2 in enumerate(chains):
                            if c2 == c:
                                continue
                            # rows of stream c2 with index >= hi are never sent before x; index < lo always are
                            if hi[x][c2] < len(ch2):
                                y = ch2[hi[x][c2]]
                                if (x, y) not in decided and tb.est[y] < tb.lst[x] + tb.dur[x]:
                                    forced.append((x, y))
                            if lo[x][c2] > 0:
                                y = ch2[lo[x][c2] - 1]
                                if (y, x) not in decided and tb.est[x] < tb.lst[y] + tb.dur[y]:
                                    forced.append((y, x))
                for a, b in forced:
                    if (a, b) in decided:
                        continue
                    log("always", r, a, b)
                    if not impose(a, b):
                        return False
                    changed = True
            # ---- P: both orders of a same-queue pair ----------------------------------------------------
            if self.pairs:
                for f, g, sh, pf, pg in self.cpl:
                    for kf in range(inst.nf(f.name)):
                        for kg in range(inst.nf(g.name)):
                            x, y = hop(f.name, kf, sh[0]), hop(g.name, kg, sh[0])
                            if (x, y) in decided or (y, x) in decided:
                                continue
                            if not any(tb.est[hop(f.name, kf, p)] < tb.lst[hop(g.name, kg, p)] + g.length and
                                       tb.est[hop(g.name, kg, p)] < tb.lst[hop(f.name, kf, p)] + f.length for p in sh):
                                continue
                            a = tb.trial(order_arcs(f, kf, g, kg, sh, pf, pg))
                            b = tb.trial(order_arcs(g, kg, f, kf, sh, pg, pf))
                            if a is None and b is None:
                                log("reject", "pair, both orders", x, y)
                                return False
                            if a is None:
                                log("pair", y, x)
                                if not impose(y, x):
                                    return False
                                changed = True
                            elif b is None:
                                log("pair", x, y)
                                if not impose(x, y):
                                    return False
                                changed = True
            if not changed:
                log("end")
                return True


def check(inst, jlds, links=True, cus=True, fifo=True, pairs=False, stats=None, trace=None):
    """True = not rejected (may still be unschedulable).  False = certainly not schedulable."""
    c = Checker(inst, links, cus, fifo, pairs, stats, trace)
    for j in jlds:
        if not c.add_jld(*j):
            return False
    return c.run()


# --------------------------------------------------------------------------------------------------
# referee
# --------------------------------------------------------------------------------------------------
def exact(inst, jlds, fifo=True, time_limit=20.0, want_schedule=False, compact=False):
    """True / False / None (time limit).  Same constraints as the table, decided by CP-SAT.
    want_schedule: return the start times instead of True;  compact: the schedule with the smallest sum of starts."""
    from ortools.sat.python import cp_model
    tb, ok = build(inst, jlds)
    if not ok:
        return False
    m = cp_model.CpModel()
    s = {n: m.NewIntVar(tb.est[n], tb.lst[n], n) for n in tb.est}
    iv = {n: m.NewIntervalVar(s[n], tb.dur[n], s[n] + tb.dur[n], "i" + n) for n in tb.est}
    for u in tb.out:
        for v, w in tb.out[u]:
            m.Add(s[v] >= s[u] + w)
    for r, chains in resources(inst).items():
        m.AddNoOverlap([iv[x] for ch in chains for x in ch])
    if fifo:
        for f, g, sh, pf, pg in coupled(inst):
            for kf in range(inst.nf(f.name)):
                for kg in range(inst.nf(g.name)):
                    b = m.NewBoolVar(f"o_{f.name}{kf}_{g.name}{kg}")
                    for p in sh:
                        m.Add(s[hop(f.name, kf, p)] + f.length <= s[hop(g.name, kg, p)]).OnlyEnforceIf(b)
                        m.Add(s[hop(g.name, kg, p)] + g.length <= s[hop(f.name, kf, p)]).OnlyEnforceIf(b.Not())
                    m.Add(s[hop(f.name, kf, pf)] + f.length <= s[hop(g.name, kg, pg)] + g.length).OnlyEnforceIf(b)
                    m.Add(s[hop(g.name, kg, pg)] + g.length <= s[hop(f.name, kf, pf)] + f.length).OnlyEnforceIf(b.Not())
    if compact:
        m.Minimize(sum(s.values()))
    sol = cp_model.CpSolver()
    sol.parameters.max_time_in_seconds = time_limit
    sol.parameters.num_workers = 1
    st = sol.Solve(m)
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {n: sol.Value(s[n]) for n in s} if want_schedule else True
    if st == cp_model.INFEASIBLE:
        return False
    return None
