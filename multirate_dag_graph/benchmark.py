"""Benchmark: matrix backend (multirate_dag) vs graph backend (this package).

For each WATERS-generated task set we build ONE representative single-rate DAG
with each backend (identical structure, independent objects) and time the
analysis operations that differ between the two formulations:

  cycle      : has_cycle()
  reach      : full all-pairs reachability  (matrix closure  vs  reverse-topo desc)
  reduce     : transitive reduction         (T & ~(T.D)       vs  per-node desc test)
  longest    : longest WCET path            (maxProduct fixpt vs  topo DP)
  timing     : EST/LST/EFT/LFT              (fixpoint iter    vs  topo passes)
  latency    : data-age + reaction over all chains (reactions, reachability prebuilt)

Each result is cross-checked for equality so we know the graph version is a
faithful drop-in. Run:

    python -m multirate_dag_graph.benchmark              # default sweep
    python -m multirate_dag_graph.benchmark 60 150 300   # custom node targets
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from multirate_dag.dag import SingleRateDAG
from multirate_dag.latency import chain_latencies
from multirate_dag_graph.graph_dag import GraphDAG
from multirate_dag_graph.waters import build_single_dag, generate_taskset

# pool kept small so HP = lcm(pool) (= 1000 here) is fixed while node count
# scales with the number of generated tasks.
DEFAULT_POOL = [10, 20, 50, 100, 1000]
DEFAULT_TARGETS = [200, 400, 700, 1200]
MATRIX_NODE_CAP = 450  # skip the O(n^3) matrix backend above this (too slow in pure Python)


def _time(fn: Callable, repeat: int) -> Tuple[float, object]:
    """Return (best_seconds, last_result) over `repeat` runs."""
    best = float("inf")
    result = None
    for _ in range(repeat):
        t0 = time.perf_counter()
        result = fn()
        dt = time.perf_counter() - t0
        if dt < best:
            best = dt
    return best, result


def _repeats(n: int) -> int:
    return 5 if n < 120 else (2 if n < 300 else 1)


def _node_count(tasks, hp) -> int:
    return sum(int(round(hp / t.period)) for t in tasks)


def _edge_count(dag) -> int:
    return sum(len(dag.successors(n.node_id)) for n in dag.nodes)


def _run_ops(make_dag: Callable, chains, num_proc: int, rep: int) -> Dict:
    """Time each analysis op on a backend. `make_dag` builds a fresh DAG.

    Read-only ops run on one prebuilt DAG with ``clear_cache()`` before each
    repetition, so every run recomputes from scratch (no cached-result bias)
    while excluding DAG-build time. The mutating reduction rebuilds per run.
    """
    out: Dict[str, float] = {}
    results: Dict[str, object] = {}
    d = make_dag()

    def cycle():
        d.clear_cache()
        return d.has_cycle()
    out["cycle"], results["cycle"] = _time(cycle, rep)

    def reach():
        d.clear_cache()
        return d.compute_reachability()
    out["reach"], _ = _time(reach, rep)

    def longest():
        d.clear_cache()
        return d.longest_path_wcet()
    out["longest"], results["longest"] = _time(longest, rep)

    def timing():
        d.clear_cache()
        d.compute_timing()
        return {nd.node_id: (round(nd.est, 9), round(nd.lft, 9))
                for nd in d.job_nodes()}
    out["timing"], results["timing"] = _time(timing, rep)

    # transitive reduction mutates the graph -> rebuild a fresh DAG each run
    def reduce_once():
        dd = make_dag()
        dd.reduce_redundant_edges()
        return dd.edges()
    out["reduce"], results["reduce_edges"] = _time(reduce_once, rep)

    # chain latency: prebuild reachability + timing, then time the reactions
    dl = make_dag()
    dl.compute_timing()
    dl.compute_reachability()
    out["latency"], results["latency"] = _time(
        lambda: chain_latencies(dl, chains), rep)

    out["total"] = sum(out[k] for k in ("cycle", "reach", "reduce",
                                        "longest", "timing", "latency"))
    return {"time": out, "result": results}


def _assert_equiv(mat: Dict, gra: Dict) -> List[str]:
    """Return a list of mismatches between matrix and graph results."""
    issues: List[str] = []
    mr, gr = mat["result"], gra["result"]
    if mr["cycle"] != gr["cycle"]:
        issues.append(f"cycle: {mr['cycle']} vs {gr['cycle']}")
    if mr["reduce_edges"] != gr["reduce_edges"]:
        issues.append("reduced edge sets differ")
    if abs(float(mr["longest"]) - float(gr["longest"])) > 1e-6:
        issues.append(f"longest: {mr['longest']} vs {gr['longest']}")
    if mr["timing"] != gr["timing"]:
        # tolerate tiny float diffs
        diffs = [k for k in mr["timing"]
                 if abs(mr["timing"][k][0] - gr["timing"][k][0]) > 1e-6
                 or abs(mr["timing"][k][1] - gr["timing"][k][1]) > 1e-6]
        if diffs:
            issues.append(f"timing differs on {len(diffs)} jobs (e.g. {diffs[:3]})")
    for cn in mr["latency"]:
        ma, mreact = mr["latency"][cn]
        ga, greact = gr["latency"].get(cn, (None, None))
        if ga is None or abs(ma - ga) > 1e-6 or abs(mreact - greact) > 1e-6:
            issues.append(f"latency[{cn}]: {(ma, mreact)} vs {(ga, greact)}")
    return issues


def run_config(target_nodes: int, pool, num_chains: int, seed: int,
               num_proc: int = 4) -> Dict:
    tasks, edges, chains = generate_taskset(
        target_nodes, pool, num_chains=num_chains, seed=seed)
    hp = build_single_dag(tasks, edges, GraphDAG).hp
    n = _node_count(tasks, hp)
    rep = _repeats(n)

    graph = _run_ops(lambda: build_single_dag(tasks, edges, GraphDAG),
                     chains, num_proc, rep)
    e = _edge_count(build_single_dag(tasks, edges, GraphDAG))

    matrix = None
    issues: List[str] = []
    if n <= MATRIX_NODE_CAP:
        matrix = _run_ops(lambda: build_single_dag(tasks, edges, SingleRateDAG),
                          chains, num_proc, rep)
        issues = _assert_equiv(matrix, graph)

    return {
        "n": n, "e": e, "tasks": len(tasks), "chains": len(chains),
        "graph": graph["time"], "matrix": matrix["time"] if matrix else None,
        "issues": issues,
    }


def main() -> None:
    targets = [int(x) for x in sys.argv[1:]] or DEFAULT_TARGETS
    pool = DEFAULT_POOL

    print("=" * 92)
    print("  matrix (multirate_dag)  vs  graph (multirate_dag_graph)  "
          "- analysis time on WATERS DAGs")
    print(f"  period pool = {pool}  (HP = lcm = {1000})")
    print("=" * 92)
    header = (f"{'nodes':>6} {'edges':>6} {'tasks':>6} | "
              f"{'op':>8} {'matrix(ms)':>12} {'graph(ms)':>11} {'speedup':>9}")
    ops = ["cycle", "reach", "reduce", "longest", "timing", "latency", "total"]

    for tgt in targets:
        r = run_config(tgt, pool, num_chains=4, seed=tgt)
        print("\n" + "-" * 92)
        print(f"{r['n']:>6} {r['e']:>6} {r['tasks']:>6} | "
              f"target_nodes={tgt}  chains={r['chains']}")
        print(header)
        for op in ops:
            g = r["graph"][op] * 1e3
            if r["matrix"] is not None:
                m = r["matrix"][op] * 1e3
                sp = (m / g) if g > 0 else float("inf")
                print(f"{'':>6} {'':>6} {'':>6} | {op:>8} "
                      f"{m:>12.3f} {g:>11.3f} {sp:>8.1f}x")
            else:
                print(f"{'':>6} {'':>6} {'':>6} | {op:>8} "
                      f"{'(skipped)':>12} {g:>11.3f} {'-':>9}")
        if r["matrix"] is not None:
            verdict = "OK (identical results)" if not r["issues"] else \
                      "MISMATCH: " + "; ".join(r["issues"])
            print(f"  cross-check: {verdict}")
        else:
            print(f"  matrix backend skipped (n={r['n']} > {MATRIX_NODE_CAP})")

    print("\n" + "=" * 92)


if __name__ == "__main__":
    main()
