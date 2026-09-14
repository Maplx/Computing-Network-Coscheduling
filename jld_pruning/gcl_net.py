"""Fixed-GCL network feasibility filter for gjlds (user's 08-25 hypothesis).

Independent of the DA-bound layer (ejld_core / ejld_pair are untouched): a gjld
INDUCES a set of flows (one frame per inter-ECU producer job that is read by at
least one consumer job — sent once, after the producer finishes, needed by the
EARLIEST reader), every task edge has a GIVEN PCP -> queue (q3 or q4 on every link
of its route), and every output port has a FIXED GCL.  The gjld is PRUNED if some
flow cannot be given one window per hop such that the frame arrives before the
consumer's latest start  d(C_j) - W_c.

Topology = jld_pruning/topo.txt (4 switches in a ring, end stations S1,S2 on sw00,
RS on sw03; the file's duplicated "S1" key with port p3 is S2).  Routes are given
manually (project rule: no routing): S1<->S2 via sw00; S1<->RS via sw01;
S2<->RS via sw02.  Tasks are placed on {S1,S2,RS} at random; same-ECU edges
induce no flow.

GCL per directed link (= output port): period TG=5, offset o random per port,
q3 open [o, o+1), q4 open [o+2, o+3), frame tau=1  =>  ONE frame per window.

Two checks per gjld (both SOUND for pruning: they only reject gjlds no window
assignment can realize):
  solo : every flow ALONE (no contention) can traverse its route in time --
         earliest send r(P_i)+Wp, windows chained hop by hop, arrival <= latest.
  link : per directed link + queue, the frames that must cross it (each with its
         contention-free earliest slot time from the hops before it and latest slot
         time from the hops after it) are matched to that link's windows by EDF
         over slots (exact for unit frames on one resource).  Necessary, not
         sufficient (cross-link coupling of one flow's hops is relaxed).
Plus a constructive greedy (multi-hop list scheduling by flow deadline): if it
succeeds the gjld is PROVEN network-feasible ("net-ok"); otherwise undecided.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import Dict, List, Tuple

TG = 5                       # GCL period
TAU = 1                      # frame length (time units = ms, same grid as W=1)
QUEUES = ("q3", "q4")
Q_OFF = {"q3": 0, "q4": 2}   # window start relative to the port offset o
ECUS = ("S1", "S2", "RS")

# ---- topology (from topo.txt) and manual routes --------------------------------
_UNDIRECTED = [("sw00", "sw01"), ("sw00", "sw02"), ("sw01", "sw03"), ("sw02", "sw03"),
               ("S1", "sw00"), ("S2", "sw00"), ("RS", "sw03")]
_PATHS = {
    ("S1", "S2"): ("S1", "sw00", "S2"),
    ("S1", "RS"): ("S1", "sw00", "sw01", "sw03", "RS"),
    ("S2", "RS"): ("S2", "sw00", "sw02", "sw03", "RS"),
}


def _route(a, b):
    if (a, b) in _PATHS:
        p = _PATHS[(a, b)]
    else:
        p = tuple(reversed(_PATHS[(b, a)]))
    for x, y in zip(p, p[1:]):
        assert (x, y) in _UNDIRECTED or (y, x) in _UNDIRECTED
    return tuple(zip(p, p[1:]))           # directed links


ROUTES: Dict[Tuple[str, str], Tuple[Tuple[str, str], ...]] = {}
for _a in ECUS:
    for _b in ECUS:
        if _a != _b:
            ROUTES[(_a, _b)] = _route(_a, _b)
LINKS = sorted({l for r in ROUTES.values() for l in r})


# ---------------------------------------------------------------------------------
# contention-free best-case arrival under a parametric fixed GCL
# ---------------------------------------------------------------------------------
# `ports` here is just {link: offset o}; queue q3's window opens at o (mod TG) and
# q4's at o + OPEN, each OPEN time units wide, one frame (TAU=1) per start. These
# two functions are the whole network side of the GCL pruning test: chain the
# earliest window hop by hop and compare the arrival against the consumer's latest
# start. Every quantity is a best case, so an arrival that is already too late is a
# PROOF that the dependency cannot be served (sound; the converse does not hold).

def next_start(o, q, TG, OPEN, t):
    """Earliest frame start >= t inside a window of queue q (frame length 1)."""
    s = (o + (0 if q == "q3" else OPEN)) % TG
    last = OPEN - 1                                   # latest start offset in window
    base = (t // TG) * TG
    for k in (-1, 0, 1):
        lo, hi = base + k * TG + s, base + k * TG + s + last
        if t <= hi:
            return max(t, lo)
    raise AssertionError


def arrival(ports, route, q, TG, OPEN, ready):
    """Best-case arrival of a frame released at `ready` after walking `route`."""
    for link in route:
        ready = next_start(ports[link], q, TG, OPEN, ready) + 1
    return ready


class Port:
    """Fixed GCL of one directed link: window of queue q starts at
    o + Q_OFF[q] (mod TG), length 1 = one frame."""
    __slots__ = ("o",)

    def __init__(self, o):
        self.o = o

    def slot_start(self, q):
        return (self.o + Q_OFF[q]) % TG

    def next_slot(self, q, t):
        """Earliest window start >= t of queue q."""
        s = self.slot_start(q)
        k = -((s - t) // TG)              # ceil((t - s) / TG)
        return s + k * TG

    def prev_slot(self, q, t):
        """Latest window start <= t of queue q."""
        s = self.slot_start(q)
        return s + ((t - s) // TG) * TG


@dataclass
class NetSetup:
    """One random network instance for a chain: task->ECU, edge->queue, port offsets."""
    ecu: tuple                 # per task
    queue: tuple               # per edge
    ports: dict                # directed link -> Port

    @staticmethod
    def draw(n_tasks, rng):
        ecu = tuple(rng.choice(ECUS) for _ in range(n_tasks))
        queue = tuple(rng.choice(QUEUES) for _ in range(n_tasks - 1))
        ports = {l: Port(rng.randrange(TG)) for l in LINKS}
        return NetSetup(ecu, queue, ports)

    def remote(self, e):
        return self.ecu[e] != self.ecu[e + 1]

    def route(self, e):
        return ROUTES[(self.ecu[e], self.ecu[e + 1])]


@dataclass
class Flow:
    edge: int
    prod: int
    est: int                   # earliest send = r(P_i) + Wp
    lst: int                   # latest ARRIVAL = min over readers d(C_j) - Wc
    route: tuple
    queue: str


def gjld_flows(per, hp, setup: NetSetup, reads_per_edge, W=1) -> List[Flow]:
    """Flows induced by a gjld (reads_per_edge[e][j] = producer read by consumer j)."""
    flows = []
    for e, reads in enumerate(reads_per_edge):
        if not setup.remote(e):
            continue
        Tp, Tc = per[e], per[e + 1]
        first = {}
        for j, i in enumerate(reads):
            first.setdefault(i, j)
        for i, j in first.items():
            flows.append(Flow(e, i, i * Tp + W, (j + 1) * Tc - W,
                              setup.route(e), setup.queue[e]))
    return flows


def _fwd(ports, f: Flow):
    """Contention-free earliest slot start on every hop (and arrival)."""
    t, ests = f.est, []
    for l in f.route:
        t = ports[l].next_slot(f.queue, t)
        ests.append(t)
        t += TAU
    return ests, t


def _bwd(ports, f: Flow):
    """Contention-free latest slot start on every hop."""
    t, lsts = f.lst, []
    for l in reversed(f.route):
        t = ports[l].prev_slot(f.queue, t - TAU)
        lsts.append(t)
    return lsts[::-1]


def check_solo(ports, flows) -> bool:
    return all(_fwd(ports, f)[1] <= f.lst for f in flows)


def check_links(ports, flows) -> bool:
    """Per (link, queue) EDF matching of unit frames to windows. Sound necessary
    condition for the existence of a full window assignment."""
    per_link: Dict[Tuple[tuple, str], list] = {}
    for f in flows:
        ests, arr = _fwd(ports, f)
        if arr > f.lst:
            return False
        lsts = _bwd(ports, f)
        for l, a, b in zip(f.route, ests, lsts):
            per_link.setdefault((l, f.queue), []).append((a, b))
    for (l, q), frames in per_link.items():
        # slots are s + k*TG; process in time order, EDF among released frames
        frames.sort()                                  # by est
        heap, idx, t = [], 0, None
        n = len(frames)
        while idx < n or heap:
            if not heap:
                t = frames[idx][0]                     # jump to next release
            t = ports[l].next_slot(q, t)
            while idx < n and frames[idx][0] <= t:
                heapq.heappush(heap, frames[idx][1])
                idx += 1
            if heap:
                dl = heapq.heappop(heap)
                if dl < t:
                    return False
                t += TG                                # this window consumed
            # else: loop jumps to the next release
    return True


def greedy_assign(ports, flows) -> bool:
    """Constructive multi-hop list scheduling (flows by latest arrival; each hop
    takes the earliest free window). Success => the gjld IS network-feasible."""
    used = set()                                       # (link, queue, slot start)
    for f in sorted(flows, key=lambda f: (f.lst, f.est)):
        t = f.est
        for l in f.route:
            s = ports[l].next_slot(f.queue, t)
            while (l, f.queue, s) in used:
                s += TG
            used.add((l, f.queue, s))
            t = s + TAU
        if t > f.lst:
            return False
    return True


def classify(ports, flows):
    """-> 'pruned-solo' | 'pruned-link' | 'ok' (proven feasible) | 'undecided'."""
    if not check_solo(ports, flows):
        return "pruned-solo"
    if not check_links(ports, flows):
        return "pruned-link"
    if greedy_assign(ports, flows):
        return "ok"
    return "undecided"


# ---- self-test: link check vs brute-force window assignment -------------------
def _brute_feasible(ports, flows, hp):
    """Exhaustive search over window assignments (tiny instances only)."""
    order = sorted(range(len(flows)), key=lambda k: flows[k].lst)
    used = set()

    def rec(k):
        if k == len(order):
            return True
        f = flows[order[k]]

        def hop(h, t):
            if h == len(f.route):
                return t <= f.lst
            l = f.route[h]
            s = ports[l].next_slot(f.queue, t)
            while s + TAU <= f.lst:
                key = (l, f.queue, s)
                if key not in used:
                    used.add(key)
                    if hop(h + 1, s + TAU):
                        used.discard(key)
                        return True
                    used.discard(key)
                s += TG
            return False

        # need full backtracking across flows: try every assignment of this flow
        return _rec_flow(f, 0, f.est, lambda: rec(k + 1))

    def _rec_flow(f, h, t, cont):
        if h == len(f.route):
            return t <= f.lst and cont()
        l = f.route[h]
        s = ports[l].next_slot(f.queue, t)
        while s + TAU <= f.lst:
            key = (l, f.queue, s)
            if key not in used:
                used.add(key)
                ok = _rec_flow(f, h + 1, s + TAU, cont)
                used.discard(key)
                if ok:
                    return True
            s += TG
        return False

    return rec(0)


def _selftest(trials=300, seed=0):
    import random
    rng = random.Random(seed)
    stats = {"pruned-solo": 0, "pruned-link": 0, "ok": 0, "undecided": 0}
    for trial in range(trials):
        n = rng.randint(3, 6)
        per = [rng.choice([5, 10, 15]) for _ in range(n)]
        hp = 30
        setup = NetSetup.draw(n, rng)
        if trial % 2:                                  # contention-heavy half: same
            setup.ecu = tuple(ECUS[k % 2] for k in range(n))   # two ECUs, all edges remote
            setup.queue = tuple("q3" for _ in range(n - 1))    # same queue everywhere
        slack = rng.choice([0, 6, 12])
        reads = []
        for Tp, Tc in zip(per, per[1:]):
            m, np_ = hp // Tc, hp // Tp
            r, last = [], 0
            for j in range(m):
                hi = min(np_ - 1, ((j + 1) * Tc - 2 - slack) // Tp)
                last = rng.randint(last, max(last, hi))
                r.append(min(last, np_ - 1))
            reads.append(tuple(r))
        flows = gjld_flows(per, hp, setup, reads)
        if len(flows) > 12:
            continue
        c = classify(setup.ports, flows)
        stats[c] += 1
        truth = _brute_feasible(setup.ports, flows, hp)
        if c.startswith("pruned"):
            assert not truth, ("over-prune", per, setup.ecu, setup.queue, reads, c)
        if c == "ok":
            assert truth, ("false ok", per, reads)
    print("gcl_net self-test passed:", stats)


if __name__ == "__main__":
    _selftest()
