"""Scale tasks / data edges / chains and compare matrix C++ vs Python graph.

Three increasing cases, starting at 5 tasks / 15 chains. Every task participates
in a data edge (no isolated tasks) -- tasks form a single alternating-period
path T0->T1->..., so there are (tasks-1) cross-period data edges and the chains
are sub-paths of that path. Fixed period set [10,20] (HP=20), psi=0 aligned.

Both backends run the full "find optimal DAG" pipeline. Raw data is saved to
results_scaling.{csv,json}. Run:  python cpp_benchmark/bench_scaling.py
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parent
for _p in (str(_REPO), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from multirate_dag.dag import SingleRateDAG
from multirate_dag.models import hyperperiod
from multirate_dag_graph.graph_dag import GraphDAG
from multirate_dag_graph.waters import generate_connected_tasks
from bench_waters import run_python                      # full pipeline, timed (pick backend)
from synth_compare import export_taskset, run_cpp, scale_utilization

TS_FILE = _HERE / "_scaling_ts.txt"
CSV_OUT = _HERE / "results_scaling.csv"
JSON_OUT = _HERE / "results_scaling.json"
NPROC = 4
PY_MATRIX_NODE_CAP = 40     # Python matrix O(n^3 log n) is slow; only on small DAGs

# Geometric-ladder periods (10,20,40,...) => big hyper-period => many job nodes
# per DAG, while every edge stays q=2 (candidates ~ 3^(tasks-1)). Few chains so
# the per-candidate evaluation (O(n^3) per chain in the C++ matrix tool) stays
# tractable -- the point here is the per-DAG node size, not the chain count.
# (num_tasks, num_chains) -- increasing; nodes ~ 2^tasks
CASES = [(5, 3), (6, 3), (7, 3)]


def run_case(num_tasks, num_chains, seed=1):
    tasks, edges, chains = generate_connected_tasks(num_tasks, num_chains,
                                                    ladder=True, base_period=10.0,
                                                    seed=seed)
    tasks = scale_utilization(tasks, NPROC)
    hp = hyperperiod(tasks)
    nodes = sum(int(round(hp / t.period)) for t in tasks)
    export_taskset(tasks, edges, chains, NPROC, TS_FILE, prec_edges=[])
    cpp = run_cpp(TS_FILE)
    py_graph = run_python(tasks, edges, [], chains, NPROC, dag_factory=GraphDAG)
    py_matrix = (run_python(tasks, edges, [], chains, NPROC, dag_factory=SingleRateDAG)
                 if nodes <= PY_MATRIX_NODE_CAP else None)
    return {"tasks": len(tasks), "data_edges": len(edges), "chains": len(chains),
            "hp": hp, "nodes": nodes, "cpp": cpp,
            "py_graph": py_graph, "py_matrix": py_matrix}


def main():
    results = [run_case(t, c) for t, c in CASES]

    print("=" * 100)
    print("  SCALING with a LARGE hyper-period (geometric ladder 10,20,40,...) "
          "=> big DAGs; every task has an edge")
    print(f"  psi=0 (same candidate space), {NPROC} cores")
    print("=" * 100)
    print(f"  {'tasks':>5} {'data':>5} {'nodes':>6} {'cand':>6} | "
          f"{'C++matrix':>10} {'Py matrix':>10} {'Py graph':>10} | "
          f"{'graph/Pymat':>12} {'graph/C++':>10}")
    print("  " + "-" * 96)
    for r in results:
        c = r["cpp"]; pg = r["py_graph"]; pm = r["py_matrix"]
        cand = int(c.get("generated", -1))
        cm = c.get("total_ms", 0.0); gm = pg["total_ms"]
        pmm = pm["total_ms"] if pm else None
        algo = (f"{pmm / gm:>10.1f}x" if pm and gm else f"{'(skip)':>11}")
        lang = (f"{cm / gm:>9.2f}x" if gm else "")
        pm_s = f"{pmm:>10.1f}" if pm else f"{'(skip)':>10}"
        print(f"  {r['tasks']:>5} {r['data_edges']:>5} {r['nodes']:>6} {cand:>6} | "
              f"{cm:>10.1f} {pm_s} {gm:>10.1f} | {algo:>12} {lang:>10}")
    print("  " + "-" * 96)
    print("  graph/Pymat = Python-matrix / Python-graph  (SAME language => pure ALGORITHM effect)")
    print("  graph/C++   = C++-matrix / Python-graph      (algorithm + language mixed)")

    rows = []
    for r in results:
        base = {k: r[k] for k in ("tasks", "data_edges", "chains", "hp", "nodes")}
        c, pg, pm = r["cpp"], r["py_graph"], r["py_matrix"]
        rows.append({**base, "backend": "cpp_matrix",
                     "candidates": int(c.get("generated", -1)),
                     "gen_ms": c.get("gen_ms", -1), "eval_ms": c.get("eval_ms", -1),
                     "total_ms": c.get("total_ms", -1),
                     "best_age": c.get("best_age", -1), "best_react": c.get("best_react", -1)})
        if pm:
            rows.append({**base, "backend": "py_matrix", "candidates": pm["candidates"],
                         "gen_ms": pm["gen_ms"], "eval_ms": pm["eval_ms"],
                         "total_ms": pm["total_ms"],
                         "best_age": pm["best_age"], "best_react": pm["best_react"]})
        rows.append({**base, "backend": "py_graph",
                     "candidates": pg["candidates"],
                     "gen_ms": pg["gen_ms"], "eval_ms": pg["eval_ms"],
                     "total_ms": pg["total_ms"],
                     "best_age": pg["best_age"], "best_react": pg["best_react"]})
    with open(CSV_OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    with open(JSON_OUT, "w") as fh:
        json.dump(results, fh, indent=2, default=str)
    print(f"\n  raw data saved: {CSV_OUT.name}, {JSON_OUT.name}")
    print("=" * 96)


if __name__ == "__main__":
    main()
