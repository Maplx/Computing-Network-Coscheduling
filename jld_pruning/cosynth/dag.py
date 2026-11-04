"""Layered multi-chain DAG instances for the co-synthesis model.

draw_dag_instance(widths, rng, ...): tasks arranged in layers of the given
widths; every task of layer k+1 reads >= 1 task of layer k and every task of
layer k feeds >= 1 task of layer k+1 (extra edges with probability p_extra);
chains = all source->sink paths (capped at max_chains, sampled uniformly if
more), L_c = alpha * sum(distinct periods on the chain). Tasks placed on the
three ECUs of gcl_net at random (cus_per_ecu computing units each), queues and
GCL offsets random."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import random

from cosynth import Instance
from gcl_net import ECUS, LINKS, QUEUES


def draw_dag_instance(widths, rng: random.Random, pool=(10, 30, 50, 100), wmode="w1",
                      TG=5, OPEN=2, alpha=1.0, p_extra=0.3, max_chains=60,
                      cus_per_ecu=1, placement="random"):
    layers, t = [], 0
    for w in widths:
        layers.append(list(range(t, t + w)))
        t += w
    n = t
    per = [rng.choice(pool) for _ in range(n)]
    wc = [1] * n if wmode == "w1" else [max(1, T // 4) for T in per]
    edges = set()
    for a, b in zip(layers, layers[1:]):
        for v in b:
            edges.add((rng.choice(a), v))
        for u in a:
            if not any((u, v) in edges for v in b):
                edges.add((u, rng.choice(b)))
        for u in a:
            for v in b:
                if rng.random() < p_extra:
                    edges.add((u, v))
    edges = tuple(sorted(edges))
    succ = {}
    for u, v in edges:
        succ.setdefault(u, []).append(v)
    paths = []

    def walk(path):
        u = path[-1]
        if u not in succ:
            paths.append(tuple(path))
            return
        for v in succ[u]:
            walk(path + [v])
    for s in layers[0]:
        walk([s])
    if len(paths) > max_chains:
        paths = rng.sample(paths, max_chains)
    chains = tuple((p, int(round(alpha * sum(set(per[x] for x in p))))) for p in paths)
    ecu = tuple(rng.choice(ECUS) for _ in range(n))
    cu = tuple(f"{ecu[k]}/cu{rng.randrange(cus_per_ecu)}" for k in range(n))
    queue = tuple(rng.choice(QUEUES) for _ in edges)
    ports = {l: rng.randrange(TG) for l in LINKS}
    return Instance(tuple(per), tuple(wc), cu, ecu, edges, queue, ports, TG, OPEN, chains)


if __name__ == "__main__":
    from cosynth import Model, Options, verify
    rng = random.Random(3)
    for widths in [(1, 3, 1), (2, 2, 2), (2, 3, 3, 2), (3, 4, 4, 3), (3, 4, 4, 4, 3)]:
        inst = draw_dag_instance(widths, rng)
        jobs = sum(inst.n_jobs(t) for t in range(len(inst.per)))
        opts = Options(objective="min_slack", da_bounds=False)
        name, dt, sol = Model(inst, opts).solve(time_limit=120)
        ex = ""
        if sol:
            ex = f" slack*={sol.objective:g} (bound {sol.bound:g}) verify={not verify(inst, sol, opts)}"
        print(f"widths={widths} tasks={len(inst.per)} edges={len(inst.edges)} chains={len(inst.chains)} "
              f"jobs={jobs} hp={inst.hp} remote={inst.n_remote()} util={inst.max_util():.2f}: "
              f"{name} {dt:.1f}s{ex}", flush=True)
