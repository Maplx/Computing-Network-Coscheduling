"""GCL slot-capacity pruning over the JLD space (flows are JLD-designated).

For each remote edge, an ejld with k distinct reads creates k flows; each flow
needs one slot per hop inside its queue's GCL windows, within a per-hop window
[earliest, latest] derived from the producer's release and the earliest reader's
deadline. Per (link, queue) the frames-to-slots problem is a convex bipartite
matching, so EDF over slots decides it exactly (necessary across hops).

Measured on the --net chains of exp_prune_main (same draws, same placement/GCL):
  REAL      contention-free realizable gjlds (existing number)
  cap_ok    REAL gjlds that also pass the per-(link,queue) slot matching
  set_del   ejlds deleted at SET level by the additive slot budget
            (flows of p + sum over other edges of their minimum flows > slots),
            per hyperperiod and per GCL-aligned interval
  after_cap gjld space after set-level capacity deletion (product of survivors)
-> figures/exp_capacity.json"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / "singlechain"))

import heapq
import itertools
import json
import random
from collections import defaultdict

from ejld_core import build_ejld_set
from dacalc import DAGraph
from exp_prune_main import local_instance
from singlechain_enhanced_n5_10 import draw_chain
from jld_pruning_singlechain_jld import NONHARM, SEED
from cosynth import TAU

NS = list(range(int(_sys.argv[1]) if len(_sys.argv) > 1 else 5,
                int(_sys.argv[2]) if len(_sys.argv) > 2 else 9))
REPS = int(_sys.argv[3]) if len(_sys.argv) > 3 else 10
EXACT_CAP = 50_000
SAMPLES = 5_000
OUT = _Path(__file__).resolve().parent / "figures"


def slots(inst, link, q):
    base = inst.ports[link] + inst.q_off[q]
    out = []
    for n in range(-1, inst.hp // inst.TG + 2):
        for ofs in range(inst.OPEN - TAU + 1):
            t = base + n * inst.TG + ofs
            if 0 <= t < inst.hp + inst.TG:
                out.append(t)
    return sorted(set(out))


def flows_of(inst, e, reads):
    """[(earliest send, latest arrival)] per distinct producer read (designated flows)."""
    p, c = inst.edges[e]
    first = {}
    for l, i in enumerate(reads):
        if i is not None:
            first.setdefault(i, l)
    return [(i * inst.per[p] + inst.wc[p], (l + 1) * inst.per[c] - inst.wc[c]) for i, l in first.items()]


def link_demand(inst, gjld):
    """{(link, q): [(a, b)]} per-hop slot windows of every flow of the gjld."""
    dem = defaultdict(list)
    for e, reads in enumerate(gjld):
        route = inst.route(e)
        if not route:
            continue
        H = len(route)
        for est, lat in flows_of(inst, e, reads):
            for h, link in enumerate(route):
                dem[(link, inst.queue[e])].append((est + h * TAU, lat - (H - h) * TAU))
    return dem


def edf_match(frames, slot_times):
    """Exact for one (link, queue): assign unit frames with windows [a,b] to slots."""
    frames = sorted(frames)
    heap, idx = [], 0
    for t in slot_times:
        while idx < len(frames) and frames[idx][0] <= t:
            heapq.heappush(heap, frames[idx][1])
            idx += 1
        if heap:
            b = heapq.heappop(heap)
            if b < t:
                return False
    return idx >= len(frames) and not heap


def capacity_ok(inst, gjld, slot_cache):
    for key, frames in link_demand(inst, gjld).items():
        if not edf_match(frames, slot_cache[key]):
            return False
    return True


def min_flows(inst, e, sets_e):
    return min(len({i for i in r if i is not None}) for r in sets_e)


def set_level_delete(inst, sets, slot_cache):
    """Additive slot budget per (link, queue): delete ejld p of edge e if
    flows(p) + sum_{e' != e} min_flows(e') > #slots, per hyperperiod and per
    GCL-aligned interval [x, y) (interval demand counts flows whose per-hop
    window lies inside the interval)."""
    ne = len(sets)
    routes = [inst.route(e) for e in range(ne)]
    keep = [list(range(len(sets[e]))) for e in range(ne)]
    n_del = 0
    for e in range(ne):
        if not routes[e]:
            continue
        others_min = defaultdict(int)             # (link,q) -> sum of min flows of other edges
        for e2 in range(ne):
            if e2 == e or not routes[e2]:
                continue
            m = min_flows(inst, e2, sets[e2])
            for link in routes[e2]:
                others_min[(link, inst.queue[e2])] += m
        new_keep = []
        for k in keep[e]:
            reads = sets[e][k]
            dead = False
            dem = link_demand(inst, [reads if x == e else [None] * len(sets[x][0]) for x in range(ne)])
            for key, frames in dem.items():
                total = len(frames) + others_min.get(key, 0)
                st = slot_cache[key]
                if total > len([t for t in st if t < inst.hp]):
                    dead = True
                    break
                # interval demand of THIS edge's frames vs slots (others ignored: sound)
                if not edf_match(frames, st):
                    dead = True
                    break
            if dead:
                n_del += 1
            else:
                new_keep.append(k)
        keep[e] = new_keep
    return keep, n_del


def main():
    rng = random.Random(SEED)
    rows = []
    for n in NS:
        for k in range(REPS):
            per = draw_chain(NONHARM, n, rng)
            if per is None:
                continue
            L = int(round(sum(set(per))))
            inst = local_instance(per, L, rng=random.Random(f"{per}-net"))
            ne = n - 1
            sets = [[tuple(p.reads) for p in build_ejld_set(inst.data_edge(e))] for e in range(ne)]
            raw = 1
            for s in sets:
                raw *= len(s)
            slot_cache = {}
            for e in range(ne):
                for link in inst.route(e):
                    key = (link, inst.queue[e])
                    if key not in slot_cache:
                        slot_cache[key] = slots(inst, link, inst.queue[e])
            keep, n_del = set_level_delete(inst, sets, slot_cache)
            after_cap = 1
            for kk in keep:
                after_cap *= len(kk)
            exact = raw <= EXACT_CAP
            srng = random.Random(hash(tuple(per)) & 0xFFFF)
            gj = itertools.product(*sets) if exact else (tuple(srng.choice(s) for s in sets) for _ in range(SAMPLES))
            n_eval = raw if exact else SAMPLES
            real = cap_ok = cap_only = 0
            for g in gj:
                gl = [list(r) for r in g]
                d, _ = DAGraph(inst, gl, comm="implicit", net="gcl").dastar()
                if d is None:
                    continue
                real += 1
                if capacity_ok(inst, gl, slot_cache):
                    cap_ok += 1
            scale = 1.0 if exact else raw / SAMPLES
            row = dict(n=n, per=per, ecu=inst.ecu, queue=inst.queue, remote=inst.n_remote(),
                       raw=raw, ejlds=sum(len(s) for s in sets), set_deleted=n_del, after_cap=after_cap,
                       real=real * scale, cap_ok=cap_ok * scale, exact=exact)
            rows.append(row)
            print(f"N={n} per={per} ecu={''.join(x[0]+x[-1] for x in inst.ecu)} rem={row['remote']}: raw={raw:.3g} "
                  f"ejlds={row['ejlds']} set-deleted={n_del} after_cap={after_cap:.3g} | REAL={row['real']:.3g} "
                  f"pass-capacity={row['cap_ok']:.3g} ({'exact' if exact else 'sampled'})", flush=True)
        (OUT / "exp_capacity.json").write_text(json.dumps(rows, indent=1))
    print("done")


if __name__ == "__main__":
    main()
