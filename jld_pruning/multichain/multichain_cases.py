"""Multi-chain task-DAG cases with SHARED tasks (N = 5..12).

Unlike the single-chain study (one long path = one cause-effect chain), here each
case is a small task DAG carrying SEVERAL cause-effect chains that OVERLAP on
shared tasks / shared data edges (the realistic situation: one task feeds many
chains). We grow the DAG from 5 to 12 tasks as a ladder of "diamonds"
(a -> {b,c} -> d) — every diamond makes two chains that share the fork node `a`
and the join node `d` — plus a few side branches.

Each case is a dict with `edges` (the DAG). Its `chains` are set at import to the
COMPLETE set of cause-effect chains = every source->sink path (all_paths), NOT a
hand-picked subset -- so the chain count is whatever the structure gives
(N = 2,2,4,4,5,8,12,15 for N = 5..12; e.g. three diamonds in series => 2^3 = 8).

Periods are assigned to nodes at COUNT time by drawing each node's period at random
from a pool (multichain_jld.py); an edge (u,v) has producer period = period[u],
consumer period = period[v]. Two pools (harmonic / non-harmonic) reuse the SAME
structures.

`draw_cases()` renders all cases in one grid figure so the structure of every
case is visible. -> figures/multichain_dags.png
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
from math import hypot

from matplotlib.patches import FancyArrowPatch, Circle

HARM_POOL = [10, 20, 40]
NONHARM_POOL = [10, 15, 20, 50]

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


# --- the 8 cases (N = 5..12), defined by EDGES only ----------------------------
# A ladder of "diamonds" a->{b,c}->d (chains share the fork a and join d) plus side
# branches. The cause-effect chains are NOT hand-picked: each case's `chains` is the
# COMPLETE set of source->sink paths (computed below by all_paths). So the chain count
# is whatever the structure gives -- N = 2,2,4,4,5,8,12,15 for N = 5..12.

CASES = {
    5: dict(edges=[(0, 1), (0, 2), (1, 3), (2, 3), (3, 4)]),                  # one diamond + tail
    6: dict(edges=[(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (4, 5)]),          # diamond + 2-node tail
    7: dict(edges=[(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (3, 5),
                   (4, 6), (5, 6)]),                                          # two diamonds in series
    8: dict(edges=[(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (3, 5),
                   (4, 6), (5, 6), (6, 7)]),                                  # two diamonds + tail node 7
    9: dict(edges=[(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (3, 5),
                   (4, 6), (5, 6), (7, 5), (6, 8)]),                          # two diamonds + extra input 7
    10: dict(edges=[(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (3, 5),
                    (4, 6), (5, 6), (6, 7), (6, 8), (7, 9), (8, 9)]),         # three diamonds in series
    11: dict(edges=[(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (3, 5),
                    (4, 6), (5, 6), (6, 7), (6, 8), (7, 9), (8, 9), (6, 10)]),  # three diamonds + side sink 10
    12: dict(edges=[(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (3, 5),
                    (4, 6), (5, 6), (6, 7), (6, 8), (7, 9), (8, 9),
                    (6, 10), (11, 4)]),                                       # + side sink 10 + extra input 11
}


def case_nodes(case):
    ns = set()
    for u, v in case["edges"]:
        ns.add(u); ns.add(v)
    return sorted(ns)


def all_paths(case):
    """The COMPLETE set of cause-effect chains = every source->sink path in the DAG
    (no hand-picked subset). DFS from every source (in-degree 0) to every sink
    (out-degree 0)."""
    nodes = case_nodes(case)
    adj = {v: [] for v in nodes}
    indeg = {v: 0 for v in nodes}
    outdeg = {v: 0 for v in nodes}
    for u, v in case["edges"]:
        adj[u].append(v); indeg[v] += 1; outdeg[u] += 1
    sinks = {v for v in nodes if outdeg[v] == 0}
    paths = []

    def dfs(u, path):
        if u in sinks:
            paths.append(path[:])
            return
        for w in sorted(adj[u]):
            dfs(w, path + [w])

    for s in sorted(v for v in nodes if indeg[v] == 0):
        dfs(s, [s])
    return paths


# chains = ALL source->sink paths (set once at import; structure-determined count).
for _case in CASES.values():
    _case["chains"] = all_paths(_case)


def periods_for_case(nodes, pool):
    """period[v] = pool[v % len(pool)] -- deterministic, varied across the DAG."""
    return {v: pool[v % len(pool)] for v in nodes}


def validate(case, n):
    """Sanity: node count == n, DAG acyclic, chains are real paths, edges covered."""
    nodes = case_nodes(case)
    assert len(nodes) == n, f"N={n}: got {len(nodes)} nodes {nodes}"
    eset = set(case["edges"])
    # acyclic via Kahn
    adj = {v: [] for v in nodes}
    indeg = {v: 0 for v in nodes}
    for u, v in case["edges"]:
        adj[u].append(v); indeg[v] += 1
    q = [v for v in nodes if indeg[v] == 0]
    seen = 0
    while q:
        x = q.pop()
        seen += 1
        for w in adj[x]:
            indeg[w] -= 1
            if indeg[w] == 0:
                q.append(w)
    assert seen == len(nodes), f"N={n}: cycle detected"
    # chains are paths whose consecutive pairs are edges
    covered = set()
    for ch in case["chains"]:
        for a, b in zip(ch, ch[1:]):
            assert (a, b) in eset, f"N={n}: chain edge {(a, b)} not in edges"
            covered.add((a, b))
    free = eset - covered
    return free  # edges not on any chain (allowed; they just multiply count freely)


# --- drawing -------------------------------------------------------------------

def _layers(nodes, edges):
    """Longest-path depth from sources -> x layer; returns {node: depth}."""
    adj = {v: [] for v in nodes}
    indeg = {v: 0 for v in nodes}
    for u, v in edges:
        adj[u].append(v); indeg[v] += 1
    depth = {v: 0 for v in nodes}
    # process in topological order
    q = [v for v in nodes if indeg[v] == 0]
    order, ind = [], dict(indeg)
    while q:
        x = q.pop(0)
        order.append(x)
        for w in adj[x]:
            depth[w] = max(depth[w], depth[x] + 1)
            ind[w] -= 1
            if ind[w] == 0:
                q.append(w)
    return depth


def _positions(nodes, edges):
    depth = _layers(nodes, edges)
    bylayer = {}
    for v in nodes:
        bylayer.setdefault(depth[v], []).append(v)
    pos = {}
    for d, vs in bylayer.items():
        vs = sorted(vs)
        k = len(vs)
        for i, v in enumerate(vs):
            y = (i - (k - 1) / 2.0)
            pos[v] = (d, y)
    return pos


def draw_case(ax, n, case):
    """Draw one DAG: nodes are tasks tau_i (no period — periods are drawn at random
    from the pool per run in multichain_jld.py, so a fixed label would be misleading).
    The cause-effect chains are listed below the DAG in tau-notation."""
    nodes = case_nodes(case)
    pos = _positions(nodes, case["edges"])
    r = 0.32
    for u, v in case["edges"]:
        x0, y0 = pos[u]; x1, y1 = pos[v]
        ux, uy = (x1 - x0), (y1 - y0)
        L = hypot(ux, uy) or 1.0
        ux, uy = ux / L, uy / L
        ax.add_patch(FancyArrowPatch(
            (x0 + ux * r, y0 + uy * r), (x1 - ux * r, y1 - uy * r),
            arrowstyle="-|>", mutation_scale=12, shrinkA=0, shrinkB=0,
            lw=1.2, color="#777", zorder=1))
    for v in nodes:
        x, y = pos[v]
        ax.add_patch(Circle((x, y), r, facecolor="#dbe9f6",
                            edgecolor="#1f5fa8", lw=1.4, zorder=2))
        ax.text(x, y, rf"$\tau_{{{v}}}$", ha="center", va="center",
                fontsize=18, zorder=3)
    xs = [p[0] for p in pos.values()]; ys = [p[1] for p in pos.values()]
    ax.set_xlim(min(xs) - 0.6, max(xs) + 0.6)
    ax.set_ylim(min(ys) - 1.7, max(ys) + 0.8)
    ax.set_aspect("equal"); ax.axis("off")
    chains = case["chains"]
    if len(chains) <= 6:                                   # list them all
        chains_txt = "\n".join(
            "$" + r"\!\to\!".join(rf"\tau_{{{c}}}" for c in ch) + "$"
            for ch in chains)
    else:                                                  # too many to list -> show 3 + count
        head = "\n".join(
            "$" + r"\!\to\!".join(rf"\tau_{{{c}}}" for c in ch) + "$"
            for ch in chains[:3])
        chains_txt = head + f"\n  … {len(chains)} source→sink chains total"
    ax.set_title(f"N={n}  ({len(nodes)} tasks, {len(case['edges'])} edges, "
                 f"{len(chains)} chains)", fontsize=13, fontweight="bold")
    ax.text(0.5, -0.06, chains_txt, transform=ax.transAxes, ha="center",
            va="top", fontsize=15, color="#222")


def draw_cases(fname="multichain_dags.png"):
    items = sorted(CASES.items())
    fig, axes = plt.subplots(2, 4, figsize=(20, 12))
    for ax, (n, case) in zip(axes.flat, items):
        draw_case(ax, n, case)
    for ax in list(axes.flat)[len(items):]:
        ax.axis("off")
    out = OUT / fname
    fig.savefig(out, dpi=170, bbox_inches="tight", facecolor="white")
    print(f"saved {out}")
    return out


if __name__ == "__main__":
    for n, case in sorted(CASES.items()):
        free = validate(case, n)
        nodes = case_nodes(case)
        tag = f"  (free edges: {sorted(free)})" if free else ""
        print(f"N={n:2d}: {len(nodes)} tasks, {len(case['edges'])} edges, "
              f"{len(case['chains'])} chains{tag}")
    draw_cases("multichain_dags.png")
