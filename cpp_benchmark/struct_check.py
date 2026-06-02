"""Structural confirmation: do the upstream C++ tool and our Python graph backend
select the SAME best DAG?

We compare the chosen DAG's cross-task **reachability** (transitive closure over
the arrangement edges + the per-task replication chain, dummy-free). Reachability
is the right invariant: the raw arrangement edges are NOT directly comparable
because the upstream `translateToEdges` emits a *minimal* set (e.g. `0_1->1_0`,
letting the replication chain `0_0->0_1->1_0` cover the rest) while our generator
emits the *full* bipartite connection (`0_0->1_0` and `0_1->1_0`); both encode the
SAME precedence. Two DAGs with equal transitive closure have equal transitive
reduction, equal latency, equal schedulability -- they are the same DAG.

Both backends select the best feasible DAG **by data age alone** (`--age-only` in
C++, sum-of-chain age in Python) -- the quantity that already matched bit-for-bit
in the timing benchmark. Edge signature is canonicalised to "<taskIdx>_<instance>"
(C++ task ids are 1-based, so we subtract 1).

For each case we report:
  * the C++ and Python selected edge sets and whether they are identical;
  * whether the C++ choice is among Python's set of age-optimal candidates
    (robust to tie-breaking when several arrangements share the min age).

Run:  python cpp_benchmark/struct_check.py [num_tasks ...]   (default 5 6 7)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parent
for _p in (str(_REPO), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from multirate_dag.generation import generate_dags
from multirate_dag.latency import chain_latencies
from multirate_dag.models import hyperperiod
from multirate_dag.schedulability import schedule_dag
from multirate_dag_graph.graph_dag import GraphDAG
from multirate_dag_graph.waters import generate_connected_tasks
from synth_compare import export_taskset, scale_utilization

SYNTH_EXE = _HERE / "synth.exe"
TS_FILE = _HERE / "_struct_ts.txt"
JSON_OUT = _HERE / "results_struct.json"
NPROC = 4
DEFAULT_TASKS = [5, 6, 7]
NUM_CHAINS = 3


def _norm_cpp(short: str) -> str:
    """C++ shortName '<id>_<k>' with 1-based task id -> '<id-1>_<k>' (0-based)."""
    g, k = short.split("_")
    return f"{int(g) - 1}_{k}"


def run_cpp_best(ts_file: Path):
    proc = subprocess.run([str(SYNTH_EXE), str(ts_file), "--age-only", "--dump-best"],
                          capture_output=True, text=True)
    edges = set()
    info = {}
    for line in proc.stdout.splitlines():
        if line.startswith("BESTEDGE "):
            _, a, b = line.split()
            edges.add((_norm_cpp(a), _norm_cpp(b)))
        else:
            k, _, v = line.partition(" ")
            if k in ("best_age", "best_react", "best_cost", "dags", "feasible"):
                info[k] = float(v)
    return frozenset(edges), info


def _cross_reach(counts, cross_edges) -> frozenset:
    """Transitive-closure cross-task reachable pairs over (replication chain per
    task) + (given cross-task arrangement edges). counts[idx] = #jobs of task idx.
    Returns canonical {('i_a','j_b'), ...} for every reachable i_a -> j_b, i != j."""
    succ = {}
    def add(u, v):
        succ.setdefault(u, set()).add(v)
    for idx, c in counts.items():
        for k in range(c - 1):
            add((idx, k), (idx, k + 1))         # replication chain
    for a, b in cross_edges:
        ai, ak = a.split("_"); bi, bk = b.split("_")
        add((int(ai), int(ak)), (int(bi), int(bk)))
    memo = {}
    def descendants(u):
        if u in memo:
            return memo[u]
        memo[u] = set()                          # guard (DAG: no real cycle)
        acc = set()
        for v in succ.get(u, ()):
            acc.add(v); acc |= descendants(v)
        memo[u] = acc
        return acc
    out = set()
    for idx, c in counts.items():
        for k in range(c):
            u = (idx, k)
            for v in descendants(u):
                if v[0] != u[0]:
                    out.add((f"{u[0]}_{u[1]}", f"{v[0]}_{v[1]}"))
    return frozenset(out)


def _py_cross_edges(dag, name2idx) -> set:
    """Raw cross-task arrangement edges of `dag` as canonical '<taskIdx>_<inst>'."""
    s = set()
    for u, v in dag.edges():
        nu, nv = dag.node(u), dag.node(v)
        if nu.task is None or nv.task is None:   # skip source/sink (non-job) nodes
            continue
        if nu.task != nv.task:
            s.add((f"{name2idx[nu.task]}_{nu.instance}",
                   f"{name2idx[nv.task]}_{nv.instance}"))
    return s


def run_py_best(tasks, edges, chains, nproc, name2idx, counts):
    chains = [c for c in chains if len(c.tasks) >= 2]
    dags = generate_dags(tasks, edges, [], reduce_edges=False,
                         dag_factory=GraphDAG, psi0=True)
    cands = []                       # (age, react, raw_cross_edges) per feasible DAG
    best = float("inf"); best_edges = None; best_age = best_react = -1.0
    for dag in dags:
        if dag.has_cycle():
            continue
        if dag.longest_path_wcet() > dag.hp + 1e-9:
            continue
        dag.compute_timing()
        lat = chain_latencies(dag, chains)
        if not schedule_dag(dag, nproc).feasible:
            continue
        if not all((c.max_age is None or lat[c.name][0] <= c.max_age + 1e-9)
                   and (c.max_reaction is None or lat[c.name][1] <= c.max_reaction + 1e-9)
                   for c in chains):
            continue
        age = sum(lat[c.name][0] for c in chains)
        react = sum(lat[c.name][1] for c in chains)
        ce = _py_cross_edges(dag, name2idx)
        cands.append((age, react, ce))
        if age < best:           # select by data age alone; first wins on ties
            best = age; best_edges = ce; best_age = age; best_react = react
    minage = min((a for a, _, _ in cands), default=None)
    # reachability closure of the min-age candidates (the age-optimal set)
    optset = {_cross_reach(counts, ce) for a, _, ce in cands
              if minage is not None and abs(a - minage) < 1e-6}
    best_reach = _cross_reach(counts, best_edges) if best_edges is not None else None
    return {"feasible": len(cands), "best_age": best_age, "best_react": best_react,
            "best_reach": best_reach, "best_edges": best_edges, "optset": optset,
            "minage": minage, "candidates": len(dags)}


def run_case(num_tasks, num_chains=NUM_CHAINS, seed=1):
    tasks, edges, chains = generate_connected_tasks(num_tasks, num_chains,
                                                    ladder=True, base_period=10.0,
                                                    seed=seed)
    tasks = scale_utilization(tasks, NPROC)
    name2idx = {t.name: i for i, t in enumerate(tasks)}
    hp = hyperperiod(tasks)
    counts = {i: int(round(hp / t.period)) for i, t in enumerate(tasks)}
    nodes = sum(counts.values())
    export_taskset(tasks, edges, chains, NPROC, TS_FILE, prec_edges=[])

    cpp_edges, cpp_info = run_cpp_best(TS_FILE)
    cpp_reach = _cross_reach(counts, cpp_edges)
    py = run_py_best(tasks, edges, chains, NPROC, name2idx, counts)

    identical = (cpp_reach == py["best_reach"])     # same closure => same DAG
    cpp_in_optset = cpp_reach in py["optset"]
    return {
        "tasks": len(tasks), "data_edges": len(edges), "chains": len(chains),
        "hp": hp, "nodes": nodes,
        "cpp_age": cpp_info.get("best_age"), "py_age": py["best_age"],
        "cpp_react": cpp_info.get("best_react"), "py_react": py["best_react"],
        "cpp_raw_edges": sorted(cpp_edges), "py_raw_edges": sorted(py["best_edges"] or []),
        "n_cpp_reach": len(cpp_reach), "n_py_reach": len(py["best_reach"] or []),
        "py_feasible": py["feasible"], "py_optimal_count": len(py["optset"]),
        "identical": identical, "cpp_choice_in_py_optimal_set": cpp_in_optset,
    }


def main():
    which = [int(a) for a in sys.argv[1:]] or DEFAULT_TASKS
    results = [run_case(t) for t in which]

    print("=" * 96)
    print("  STRUCTURAL CHECK: best DAG selected by DATA AGE -- C++ (upstream) vs Python (graph)")
    print("  comparing cross-task transitive closure (reachability) of the chosen arrangement")
    print("=" * 96)
    hdr = (f"  {'nodes':>5} {'edges':>5} | {'cpp age':>8} {'py age':>8} | "
           f"{'reach=':>6} | {'identical?':>10} {'cpp in py-opt?':>14} {'py #opt':>8}")
    print(hdr)
    print("  " + "-" * 92)
    for r in results:
        same_n = f"{r['n_cpp_reach']}/{r['n_py_reach']}"
        print(f"  {r['nodes']:>5} {r['data_edges']:>5} | "
              f"{r['cpp_age']:>8.3f} {r['py_age']:>8.3f} | "
              f"{same_n:>6} | "
              f"{('YES' if r['identical'] else 'NO'):>10} "
              f"{('YES' if r['cpp_choice_in_py_optimal_set'] else 'NO'):>14} "
              f"{r['py_optimal_count']:>8}")
    print("  " + "-" * 92)
    print("  identical?  = C++ closure == Python closure (same precedence => same DAG)")
    print("  cpp in py-opt? = C++ choice is one of Python's age-optimal arrangements")
    print("  py #opt     = how many distinct arrangements share Python's min data age (ties)")

    with open(JSON_OUT, "w") as fh:
        json.dump(results, fh, indent=2, default=str)
    print(f"\n  raw data saved: {JSON_OUT.name}")
    print("=" * 96)


if __name__ == "__main__":
    main()
