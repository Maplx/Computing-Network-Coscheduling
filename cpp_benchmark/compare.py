"""Compare the upstream C++ matrix backend vs our Python backends on identical DAGs.

For each WATERS-generated task set we build one representative single-rate DAG,
export it to a file, and time the matrix-heavy operations (cycle / reach=closure
/ longest / reduce) three ways:

  * C++ matrix  : the upstream author's actual Eigen-backed DAG class (bench.exe)
  * Python matrix : multirate_dag (boolean/max-plus matrices, pure Python)
  * Python graph  : multirate_dag_graph (classic graph algorithms)

The exported DAG drives all three, so the comparison is apples-to-apples. Results
are cross-checked (cycle verdict + reduced edge count must agree).

Build the C++ binary first (see build.sh / README), then:

    python cpp_benchmark/compare.py                 # default sweep
    python cpp_benchmark/compare.py 200 400 800      # custom node targets
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from multirate_dag.dag import SingleRateDAG
from multirate_dag_graph.graph_dag import GraphDAG
from multirate_dag_graph.waters import build_single_dag, generate_taskset

BENCH_EXE = _HERE / "bench.exe"
DAG_FILE = _HERE / "_dag.txt"
# Fixed (small) period set; DAG size grows by ADDING TASKS, not by changing periods.
DEFAULT_POOL = [5, 10, 20]            # HP = 20, fixed across all sizes
DEFAULT_TASKS = [25, 60, 120, 250, 500]
PY_MATRIX_CAP = 350                   # skip pure-Python matrix above this many nodes
OPS = ["cycle", "reach", "longest", "reduce"]


def export_dag(dag, path: Path) -> None:
    """Write a GraphDAG to the file format bench.exe reads (ids = node order)."""
    lines = [f"{len(dag.nodes)} {int(dag.hp)}"]
    for i, nd in enumerate(dag.nodes):
        lines.append(f"{i} {nd.wcet} {nd.bcet} {nd.offset} {nd.abs_deadline}")
    es = sorted((dag.index[s], dag.index[d]) for s, d in dag.edges())
    lines.append(str(len(es)))
    lines += [f"{a} {b}" for a, b in es]
    path.write_text("\n".join(lines))


def _best(fn, rep):
    b = float("inf")
    for _ in range(rep):
        t0 = time.perf_counter()
        fn()
        b = min(b, time.perf_counter() - t0)
    return b


def time_python(make_dag, rep):
    """Time the 4 ops on a Python backend (clear_cache before each run)."""
    d = make_dag()
    out = {}

    def cycle():
        d.clear_cache(); return d.has_cycle()
    out["cycle"] = _best(cycle, rep)

    def reach():
        d.clear_cache(); return d.compute_reachability()
    out["reach"] = _best(reach, rep)

    def longest():
        d.clear_cache(); return d.longest_path_wcet()
    out["longest"] = _best(longest, rep)

    def reduce_once():
        dd = make_dag(); dd.reduce_redundant_edges(); return dd
    out["reduce"] = _best(reduce_once, rep)
    return out


def reduced_edge_count(make_dag) -> int:
    dd = make_dag()
    dd.reduce_redundant_edges()
    return len(dd.edges())


def run_cpp(dag_file: Path) -> dict:
    proc = subprocess.run([str(BENCH_EXE), str(dag_file)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"bench.exe failed: {proc.stderr}")
    out = {}
    for line in proc.stdout.splitlines():
        k, _, v = line.partition(" ")
        out[k] = v
    return out


def _repeats(n: int) -> int:
    return 5 if n < 120 else (2 if n < 300 else 1)


def run_config(num_tasks: int, pool, seed: int) -> dict:
    tasks, edges, _chains = generate_taskset(num_tasks=num_tasks, period_pool=pool,
                                             num_chains=3, seed=seed)
    gdag = build_single_dag(tasks, edges, GraphDAG)
    n = len(gdag.job_nodes()) + 2
    rep = _repeats(n)

    export_dag(gdag, DAG_FILE)
    cpp = run_cpp(DAG_FILE)

    py_graph = time_python(lambda: build_single_dag(tasks, edges, GraphDAG), rep)
    py_matrix = (time_python(lambda: build_single_dag(tasks, edges, SingleRateDAG), rep)
                 if n <= PY_MATRIX_CAP else None)

    # cross-check: cycle verdict + reduced edge count agree across backends
    g_red = reduced_edge_count(lambda: build_single_dag(tasks, edges, GraphDAG))
    issues = []
    if int(cpp["reduced_edges"]) != g_red:
        issues.append(f"reduced_edges C++={cpp['reduced_edges']} vs graph={g_red}")
    if (cpp["is_cyclic"] == "1") != gdag.has_cycle():
        issues.append("cycle verdict differs")

    return {
        "n": int(cpp["n"]), "e": int(cpp["e"]), "tasks": len(tasks),
        "cpp": {op: float(cpp[op]) for op in OPS},
        "py_graph": py_graph, "py_matrix": py_matrix,
        "issues": issues, "cpp_reps": cpp.get("reps", "?"),
    }


def main() -> None:
    task_counts = [int(x) for x in sys.argv[1:]] or DEFAULT_TASKS
    pool = DEFAULT_POOL
    if not BENCH_EXE.exists():
        print(f"bench.exe not found at {BENCH_EXE} -- build it first (see README).")
        sys.exit(1)

    print("=" * 94)
    print("  C++ matrix (upstream, Eigen)  vs  Python matrix  vs  Python graph"
          "  - identical WATERS DAGs")
    print(f"  period pool = {pool} (HP=20, FIXED) -- DAG size grows by adding tasks")
    print("=" * 94)

    for nt in task_counts:
        r = run_config(nt, pool, seed=nt)
        print("\n" + "-" * 94)
        print(f"  nodes={r['n']}  edges={r['e']}  tasks={r['tasks']}  "
              f"(num_tasks={nt})")
        print(f"  {'op':>8} {'C++ matrix':>12} {'Py matrix':>12} {'Py graph':>11}"
              f"  {'C++/graph':>10}")
        for op in OPS:
            c = r["cpp"][op]  # bench.exe already reports milliseconds
            g = r["py_graph"][op] * 1e3
            pm = (f"{r['py_matrix'][op]*1e3:>12.3f}" if r["py_matrix"]
                  else f"{'(skip)':>12}")
            ratio = c / g if g > 0 else float("inf")
            print(f"  {op:>8} {c:>12.3f} {pm} {g:>11.3f}  {ratio:>9.1f}x")
        verdict = "OK" if not r["issues"] else "MISMATCH: " + "; ".join(r["issues"])
        print(f"  cross-check: {verdict}   (units = milliseconds)")

    print("\n" + "=" * 94)
    print("  C++/graph = how many times SLOWER the upstream C++ matrix op is than")
    print("  our pure-Python graph op on the SAME DAG (>1 => Python graph wins).")
    print("=" * 94)


if __name__ == "__main__":
    main()
