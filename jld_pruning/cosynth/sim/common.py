"""Simulation evaluation: shared model, random instances and schedule conventions.

Platform model (the same for every method, identical to the testbed pipeline without the testbed's DDS/host
constants): end stations (ES) with computing units (cores) attached to a line of TSN switches; one directed
link per direction; a frame occupies every link of its route for its wire time, store-and-forward with
SW_PROC per switch; links whose sender is a switch (and the host links, which carry the host shaper) have one
FIFO queue per traffic class and are gated; classes 7 and 6 carry the application flows.

Workload: periodic tasks (period T, WCET C, placement cu = "<es>:c<k>"), released at 0, implicit deadlines,
non-preemptive jobs; data edges = flows (remote, every producer job sends one frame) or local edges (same ES,
shared register); cause-effect chains with a data-age bound L = alpha * sum of the distinct periods on the chain.

Schedule convention (all methods): dict  {"<task>.<k>": start_us, "<flow>.<k>@<link>": start_us}  for every job k of
every task and every hop of every frame, integers in us within one hyperperiod (the schedule repeats).
"""
from __future__ import annotations
import json
import math
import os
import random
import sys
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))          # jld_pruning/cosynth
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(HERE))))   # repo root (multirate_dag)
from tsn_merge import Task, Flow, Instance, job, hop   # noqa: E402

MS = 1000
PERIOD_POOL = (10, 20, 50, 100)           # ms, hyperperiod 100 ms (the testbed's pool)
FRAME_BYTES = (104, 168, 452, 804, 988, 1588, 4516, 8636, 9268, 14712)   # measured Autoware message sizes
SW_PROC = 2                               # us per switch hop
CLASSES = (7, 6)


def wire_us(nbytes):
    """transmission time of one message on a 1 Gbit/s link, 1500-byte frames with 42 bytes overhead each."""
    frames = math.ceil(nbytes / 1472)
    return math.ceil((nbytes + frames * 42) * 8 / 1000)


# --------------------------------------------------------------------------------------------------
# topology: a line of switches s1 - s2 - ... - sN, every ES attached to one switch
# --------------------------------------------------------------------------------------------------
@dataclass
class Topology:
    n_sw: int
    es_at: dict                 # es name -> switch index (1-based)
    links: list                 # all directed links "a>b"
    switch_links: frozenset     # links whose sender is a switch

    def route(self, es_a, es_b):
        """links from es_a to es_b along the switch line."""
        a, b = self.es_at[es_a], self.es_at[es_b]
        r = [f"{es_a}>s{a}"]
        step = 1 if b >= a else -1
        x = a
        while x != b:
            r.append(f"s{x}>s{x + step}")
            x += step
        r.append(f"s{b}>{es_b}")
        return tuple(r)


def make_topology(n_es, n_sw, rng):
    es_names = [f"es{i + 1}" for i in range(n_es)]
    # spread the end stations over the switches (distinct switches while possible)
    slots = list(range(1, n_sw + 1))
    rng.shuffle(slots)
    es_at = {}
    for i, es in enumerate(es_names):
        es_at[es] = slots[i % n_sw] if i < n_sw else rng.randrange(1, n_sw + 1)
    links = []
    for es, sw in es_at.items():
        links += [f"{es}>s{sw}", f"s{sw}>{es}"]
    for i in range(1, n_sw):
        links += [f"s{i}>s{i + 1}", f"s{i + 1}>s{i}"]
    switch_links = frozenset(l for l in links if l.startswith("s"))
    return Topology(n_sw, es_at, links, switch_links)


# --------------------------------------------------------------------------------------------------
# random instances
# --------------------------------------------------------------------------------------------------
@dataclass
class SimInstance:
    inst: Instance
    chains: list                # (name, tasks, edges, L)
    topo: Topology
    flow_bytes: dict
    task_class: dict            # consumer task -> PCP of the flows it receives
    params: dict = field(default_factory=dict)

    def to_json(self):
        return {
            "params": self.params,
            "tasks": {t.name: {"T": t.T, "C": t.C, "cu": t.cu} for t in self.inst.tasks.values()},
            "flows": {f.name: {"src": f.src, "dst": f.dst, "length": f.length, "route": list(f.route),
                               "queue": f.queue, "bytes": self.flow_bytes[f.name]} for f in self.inst.flows.values()},
            "locals": {e: list(v) for e, v in self.inst.locals.items()},
            "chains": [{"name": c[0], "tasks": c[1], "edges": c[2], "L": c[3]} for c in self.chains],
            "hp": self.inst.hp, "switch_links": sorted(self.inst.switch_links),
        }


def uunifast(rng, n, U):
    """n utilisations summing to U (Bini & Buttazzo)."""
    us, rest = [], U
    for i in range(1, n):
        nxt = rest * rng.random() ** (1.0 / (n - i))
        us.append(rest - nxt); rest = nxt
    us.append(rest)
    return us


def draw_instance(rng: random.Random, n_tasks=12, n_es=3, n_sw=4, cores_per_es=3, n_chains=4,
                  chain_len=(3, 6), util=(0.01, 0.06), alpha=1.0, remote_frac=None, seed=None, frame_mult=1,
                  core_util=None, link_util=None, max_tries=60, shrink_to_fit=False, remote_place=False):
    """A random instance in the testbed's style.

    tasks: period from PERIOD_POOL; placement: ES and core uniformly (several tasks per core); WCET either
    C = T * u with u ~ U(util) per task (default) or, with core_util=(lo, hi), from a per-core target utilisation
    U ~ U(lo, hi) split over the core's tasks by UUniFast (C = u_i * T_i on a 50 us grid, so the core load is
    controlled whatever the number of tasks); edges: random acyclic (producer index < consumer index); chains:
    random forward paths visiting >= 2 ES; an edge whose ends sit on different ES is a flow (frame size from
    FRAME_BYTES x frame_mult, route along the switch line, class = the consumer's class), otherwise a local edge;
    with link_util=(lo, hi) all message sizes are scaled by one factor so that the busiest link's load is
    U ~ U(lo, hi) of the hyperperiod.  L = alpha * sum(distinct periods on the chain).  An instance whose timing
    table without any JLD is inconsistent (a frame cannot be delivered inside its producer's period window) is
    redrawn; the achieved loads are recorded in params.

    shrink_to_fit (utilisation sweeps, 10-28): instead of redrawing such an instance, keep it and shrink all its
    message sizes by 10 % steps until the table is consistent, so that one seed gives the SAME task graph, placement
    and chains at every link_util target (the realised load then saturates below the target on some instances; it
    is recorded in params["max_link_load"], params["shrink_steps"] counts the steps).

    remote_place (10-30): after the chains are drawn, re-place the tasks on the ES so that chain-adjacent tasks sit on
    different ES wherever a greedy n_es-colouring of the chain adjacency allows (so almost every chain edge is a
    flow; cores and WCETs are then re-drawn for the new placement).  Default off: the recorded runs keep the uniform
    placement and its rng sequence.
    """
    from tsn_merge import build
    for attempt in range(max_tries):
        si = _draw_once(rng, n_tasks, n_es, n_sw, cores_per_es, n_chains, chain_len, util, alpha, seed, frame_mult,
                        core_util, link_util, remote_place)
        if si is None:
            continue
        tb, ok = build(si.inst, [])
        steps = 0
        if not ok and shrink_to_fit:
            _cap_flows(si)                      # first shrink only the flows whose own path time cannot fit
            tb, ok = build(si.inst, [])
        while not ok and shrink_to_fit and steps < 60:
            _rescale_flows(si, 0.9)
            steps += 1
            tb, ok = build(si.inst, [])
        if ok:
            si.params["draw_attempts"] = attempt + 1
            si.params["shrink_steps"] = steps
            return si
    raise RuntimeError("no feasible instance in %d draws (loads too high for the period pool)" % max_tries)


def _cap_flows(si):
    """shrink, flow by flow, only the flows whose last frame cannot reach the consumer inside the hyperperiod
    (k hops store-and-forward: k * length <= T_src - C_src), so that one over-long flow does not force every other
    flow to shrink (the uniform shrink keeps the load mix, this keeps the load).  Refreshes params["max_link_load"]."""
    inst = si.inst
    for name, f in list(inst.flows.items()):
        src = inst.tasks[f.src]
        cap = (src.T - src.C) // len(f.route)
        nb = si.flow_bytes[name]
        while wire_us(nb) + SW_PROC > cap and nb > 64:
            nb = max(64, int(nb * 0.9))
        if nb != si.flow_bytes[name]:
            si.flow_bytes[name] = nb
            inst.flows[name] = Flow(name, f.src, f.dst, wire_us(nb) + SW_PROC, f.route, f.queue)
    _rescale_flows(si, 1.0)


def _rescale_flows(si, factor):
    """multiply every message size by `factor` (in place) and refresh the recorded link loads."""
    inst = si.inst
    for name, f in list(inst.flows.items()):
        nb = max(64, int(round(si.flow_bytes[name] * factor)))
        si.flow_bytes[name] = nb
        inst.flows[name] = Flow(name, f.src, f.dst, wire_us(nb) + SW_PROC, f.route, f.queue)
    load = {}
    for f in inst.flows.values():
        for l in f.route:
            load[l] = load.get(l, 0) + inst.nf(f.name) * f.length
    si.params["max_link_load"] = (max(load.values()) / inst.hp) if load else 0.0


def _draw_once(rng, n_tasks, n_es, n_sw, cores_per_es, n_chains, chain_len, util, alpha, seed, frame_mult,
               core_util, link_util, remote_place=False):
    topo = make_topology(n_es, n_sw, rng)
    es_names = list(topo.es_at)
    tasks = {}
    spec = []
    for i in range(n_tasks):
        T = rng.choice(PERIOD_POOL) * MS
        if core_util is None:                                            # per-task utilisation (original scheme,
            C = max(50, int(round(T * rng.uniform(*util) / 50)) * 50)       # same rng order as the recorded runs)
        es = rng.choice(es_names)
        cu = f"{es}:c{rng.randrange(cores_per_es)}"
        spec.append((f"t{i}", T, cu))
        if core_util is None:
            tasks[f"t{i}"] = Task(f"t{i}", T, C, cu)
    if core_util is not None:
        by_core = {}
        for name, T, cu in spec:
            by_core.setdefault(cu, []).append((name, T))
        for cu, lst in by_core.items():
            U = rng.uniform(*core_util)
            for (name, T), u in zip(lst, uunifast(rng, len(lst), U)):
                C = min(T - 50, max(50, int(round(T * u / 50)) * 50))
                tasks[name] = Task(name, T, C, cu)
    task_class = {t: rng.choice(CLASSES) for t in tasks}
    names = list(tasks)
    chains, edges, flows, locals_, flow_bytes = [], {}, {}, {}, {}

    def edge_of(a, b):
        key = (a, b)
        if key in edges:
            return edges[key]
        ea, eb = tasks[a].cu.split(":")[0], tasks[b].cu.split(":")[0]
        if ea == eb:
            name = f"e_{a}_{b}"
            locals_[name] = (a, b)
        else:
            name = f"f_{a}_{b}"
            nb = rng.choice(FRAME_BYTES) * frame_mult
            flow_bytes[name] = nb
            flows[name] = Flow(name, a, b, wire_us(nb) + SW_PROC, topo.route(ea, eb), task_class[b])
        edges[key] = name
        return name

    tries = 0
    while len(chains) < n_chains and tries < 50 * n_chains:
        tries += 1
        L = rng.randint(*chain_len)
        if L > n_tasks:
            L = n_tasks
        idx = sorted(rng.sample(range(n_tasks), L))          # increasing indices => acyclic
        path = [names[i] for i in idx]
        es_used = {tasks[t].cu.split(":")[0] for t in path}
        if len(es_used) < 2 and n_es > 1:
            continue                                         # a chain that never leaves its ES is not interesting here
        ch_edges = [edge_of(a, b) for a, b in zip(path, path[1:])]
        periods = sorted({tasks[t].T for t in path})
        chains.append((f"E{len(chains) + 1}", path, ch_edges, int(round(alpha * sum(periods)))))
    if len(chains) < n_chains:
        return None
    if remote_place:
        # greedy n_es-colouring of the chain adjacency: chain-adjacent tasks on different ES wherever possible
        adj = {t: set() for t in names}
        for _, path, _, _ in chains:
            for a, b in zip(path, path[1:]):
                adj[a].add(b); adj[b].add(a)
        colour = {}
        for t in sorted(names, key=lambda t: -len(adj[t])):
            used = {colour[u] for u in adj[t] if u in colour}
            free = [i for i in range(n_es) if i not in used]
            if free:
                colour[t] = rng.choice(free)
            else:                                        # no free ES: the least-used colour among the neighbours
                cnt = {i: 0 for i in range(n_es)}
                for u in adj[t]:
                    if u in colour:
                        cnt[colour[u]] += 1
                colour[t] = min(cnt, key=cnt.get)
        for t in names:                                  # new core, WCET re-drawn below for the new core groups
            tasks[t] = Task(t, tasks[t].T, tasks[t].C, f"{es_names[colour[t]]}:c{rng.randrange(cores_per_es)}")
        if core_util is not None:
            by_core = {}
            for t in names:
                by_core.setdefault(tasks[t].cu, []).append(t)
            for cu, lst in by_core.items():
                U = rng.uniform(*core_util)
                for t, u in zip(lst, uunifast(rng, len(lst), U)):
                    T = tasks[t].T
                    tasks[t] = Task(t, T, min(T - 50, max(50, int(round(T * u / 50)) * 50)), cu)
        edges.clear(); flows.clear(); locals_.clear(); flow_bytes.clear()
        chains = [(name, path, [edge_of(a, b) for a, b in zip(path, path[1:])], L) for name, path, _, L in chains]
    hp = 1
    for t in tasks.values():
        hp = hp * t.T // math.gcd(hp, t.T)
    if link_util is not None and flows:
        target = rng.uniform(*link_util)
        load = {}
        for f in flows.values():
            for l in f.route:
                load[l] = load.get(l, 0) + (hp // tasks[f.src].T) * f.length
        factor = target * hp / max(load.values())
        for name, f in list(flows.items()):
            nb = max(64, int(round(flow_bytes[name] * factor)))
            flow_bytes[name] = nb
            flows[name] = Flow(name, f.src, f.dst, wire_us(nb) + SW_PROC, f.route, f.queue)
    inst = Instance(hp=hp, tasks=tasks, flows=flows, switch_links=topo.switch_links, locals=locals_)
    load, cload = {}, {}
    for f in flows.values():
        for l in f.route:
            load[l] = load.get(l, 0) + inst.nf(f.name) * f.length
    for t in tasks.values():
        cload[t.cu] = cload.get(t.cu, 0) + inst.n(t.name) * t.C
    params = dict(n_tasks=n_tasks, n_es=n_es, n_sw=n_sw, cores_per_es=cores_per_es, n_chains=n_chains,
                  chain_len=list(chain_len), util=list(util), alpha=alpha, seed=seed, frame_mult=frame_mult,
                  core_util=list(core_util) if core_util else None, link_util=list(link_util) if link_util else None,
                  remote_place=remote_place,
                  max_link_load=(max(load.values()) / hp) if load else 0.0, max_core_load=max(cload.values()) / hp)
    return SimInstance(inst, chains, topo, flow_bytes, task_class, params)


def chain_tasks_edges(si: SimInstance):
    return si.chains


def chain_lb(si: SimInstance, tasks, edges):
    """10-26 (sim v2): the smallest worst-case data age the chain can physically have, used as the yardstick of its
    bound L = beta * chain_lb: the WCETs of its tasks + the store-and-forward transmission of its frames over every hop
    of their routes (length includes the switch processing) + at every edge where a faster task reads a slower one the
    re-read delay T_prod - T_cons (the faster consumer reads the same producer output repeatedly, so its last read of
    that output is that much older).  It ignores the waiting at period boundaries, which the schedule decides."""
    inst = si.inst
    C = sum(inst.tasks[t].C for t in tasks)
    tx = sum(len(inst.flows[e].route) * inst.flows[e].length for e in edges if e in inst.flows)
    hold = sum(max(0, inst.tasks[a].T - inst.tasks[b].T) for a, b in zip(tasks, tasks[1:]))
    return C + tx + hold


def with_beta(si: SimInstance, beta):
    """the same instance with the chain bounds L = beta * chain_lb (sim v2; with_alpha is the v1 WATERS convention)."""
    chains = [(name, tasks, edges, int(round(beta * chain_lb(si, tasks, edges)))) for name, tasks, edges, _ in si.chains]
    params = dict(si.params); params["beta"] = beta; params.pop("alpha", None)
    return SimInstance(si.inst, chains, si.topo, si.flow_bytes, si.task_class, params)


def with_alpha(si: SimInstance, alpha):
    """the same instance with the chain bounds rescaled (L = alpha * sum of distinct periods)."""
    chains = []
    for name, tasks, edges, _ in si.chains:
        periods = sorted({si.inst.tasks[t].T for t in tasks})
        chains.append((name, tasks, edges, int(round(alpha * sum(periods)))))
    params = dict(si.params); params["alpha"] = alpha
    return SimInstance(si.inst, chains, si.topo, si.flow_bytes, si.task_class, params)


# --------------------------------------------------------------------------------------------------
# schedule helpers
# --------------------------------------------------------------------------------------------------
def all_rows(inst: Instance):
    """every job and every hop name of the instance."""
    rows = []
    for t in inst.tasks.values():
        rows += [job(t.name, k) for k in range(inst.n(t.name))]
    for f in inst.flows.values():
        for k in range(inst.nf(f.name)):
            rows += [hop(f.name, k, l) for l in f.route]
    return rows


def edge_ends(inst, e):
    if e in inst.flows:
        return inst.flows[e].src, inst.flows[e].dst
    return inst.locals[e]


class Timer:
    def __init__(self):
        import time
        self.t0 = time.perf_counter()
        self._time = time

    def s(self):
        return self._time.perf_counter() - self.t0


def dump_json(obj, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, default=str)
