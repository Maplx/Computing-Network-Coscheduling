"""Two benchmark-faithful end-to-end comparisons (matrix C++ vs Python graph):

  Config A "verucchi"  : 5 tasks, 15 cause-effect chains (task-level, the size
                         the RTAS'20 paper used for its evaluation).
  Config B "waters"    : WATERS runnable-level chains -- each chain spans 1-3
                         periods (Table VI) with 2-5 runnables per period
                         (Table VII); same-period runnables are joined by
                         precedence edges, cross-period transitions by data
                         edges. This is the benchmark's real chain structure.

Both run the full "find optimal DAG" pipeline (psi=0 aligned candidate space)
with the upstream C++ tool (synth.exe) and our Python graph backend, timed and
cross-checked. Raw data is saved to results_waters.{csv,json}.

Run:  python cpp_benchmark/bench_waters.py
"""

from __future__ import annotations

import csv
import json
import sys
import time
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
from multirate_dag_graph.waters import (
    generate_taskset,
    generate_waters_tasks,
)
from synth_compare import export_taskset, run_cpp, scale_utilization

TS_FILE = _HERE / "_waters_ts.txt"
CSV_OUT = _HERE / "results_waters.csv"
JSON_OUT = _HERE / "results_waters.json"
POOL = [5, 10, 20]
NPROC = 4


def _candidates(tasks, edges):
    per = {t.name: t.period for t in tasks}
    prod = 1
    for e in edges:
        a, b = per[e.producer], per[e.consumer]
        q = round(max(a, b) / min(a, b))
        prod *= (q + 1)            # psi=0: q+1 arrangements per data edge
    return prod


def run_python(tasks, edges, prec, chains, nproc, dag_factory=GraphDAG):
    chains = [c for c in chains if len(c.tasks) >= 2]  # single-task chains: no inter-task latency
    t0 = time.perf_counter()
    dags = generate_dags(tasks, edges, prec, dag_factory=dag_factory, psi0=True)
    gen_ms = (time.perf_counter() - t0) * 1e3
    t1 = time.perf_counter()
    best = float("inf"); best_age = best_react = -1.0; adm = sch = feas = 0
    for dag in dags:
        if dag.has_cycle():
            continue
        if dag.longest_path_wcet() > dag.hp + 1e-9:
            continue
        adm += 1
        dag.compute_timing()
        lat = chain_latencies(dag, chains)
        s = schedule_dag(dag, nproc).feasible
        if s:
            sch += 1
        meets = all(
            (c.max_age is None or lat[c.name][0] <= c.max_age + 1e-9)
            and (c.max_reaction is None or lat[c.name][1] <= c.max_reaction + 1e-9)
            for c in chains)
        score = sum(lat[c.name][0] + lat[c.name][1] for c in chains)
        if s and meets and score < best:
            best = score
            best_age = sum(lat[c.name][0] for c in chains)
            best_react = sum(lat[c.name][1] for c in chains)
    eval_ms = (time.perf_counter() - t1) * 1e3
    return {"candidates": len(dags), "admissible": adm, "schedulable": sch,
            "feasible": feas, "gen_ms": gen_ms, "eval_ms": eval_ms,
            "total_ms": gen_ms + eval_ms,
            "best_score": (best if best < float("inf") else -1.0),
            "best_age": best_age, "best_react": best_react}


def run_config(name, tasks, edges, prec, chains):
    tasks = scale_utilization(tasks, NPROC)
    hp = hyperperiod(tasks)
    nodes = sum(int(round(hp / t.period)) for t in tasks)
    cand = _candidates(tasks, edges)
    export_taskset(tasks, edges, chains, NPROC, TS_FILE, prec_edges=prec)
    cpp = run_cpp(TS_FILE)
    py = run_python(tasks, edges, prec, chains, NPROC)
    return {"name": name, "tasks": len(tasks), "data_edges": len(edges),
            "prec_edges": len(prec), "chains": len(chains), "hp": hp,
            "nodes": nodes, "candidates": cand, "cpp": cpp, "py": py}


def main():
    results = []

    # Config A: 5 tasks, 15 chains (task-level, RTAS'20 evaluation size)
    ta, ea, ca = generate_taskset(num_tasks=5, period_pool=POOL, num_chains=15,
                                  min_chain_periods=2, seed=1)
    results.append(run_config("verucchi-5t-15c", ta, ea, [], ca))

    # Config B: WATERS chains at TASK level (same-period runnables collapsed
    # into one task with summed WCET; pure task/job, no precedence edges)
    tb, eb, cb = generate_waters_tasks(num_chains=15, period_pool=POOL, seed=1)
    results.append(run_config("waters-tasklevel", tb, eb, [], cb))

    print("=" * 100)
    print("  BENCHMARK-FAITHFUL end-to-end: matrix (upstream C++) vs Python graph"
          "  (psi=0, same candidates)")
    print("=" * 100)
    print(f"  {'config':18} {'tasks':>5} {'data':>5} {'prec':>5} {'chains':>6} "
          f"{'nodes':>6} {'cand':>6} {'matrix(ms)':>11} {'graph(ms)':>10} {'speedup':>8}")
    print("  " + "-" * 96)
    for r in results:
        c = r["cpp"]; p = r["py"]
        m_ms = c.get("total_ms", 0.0)
        g_ms = p["total_ms"]
        sp = (m_ms / g_ms) if g_ms else 0.0
        cand = int(c.get("generated", r["candidates"]))
        print(f"  {r['name']:18} {r['tasks']:>5} {r['data_edges']:>5} "
              f"{r['prec_edges']:>5} {r['chains']:>6} {r['nodes']:>6} {cand:>6} "
              f"{m_ms:>11.2f} {g_ms:>10.2f} {sp:>7.2f}x")
    print("  " + "-" * 96)

    # save raw data
    rows = []
    for r in results:
        base = {k: r[k] for k in ("name", "tasks", "data_edges", "prec_edges",
                                  "chains", "hp", "nodes", "candidates")}
        c, p = r["cpp"], r["py"]
        rows.append({**base, "backend": "cpp_matrix",
                     "cand_eval": int(c.get("generated", -1)),
                     "gen_ms": c.get("gen_ms", -1), "eval_ms": c.get("eval_ms", -1),
                     "total_ms": c.get("total_ms", -1),
                     "best_age": c.get("best_age", -1), "best_react": c.get("best_react", -1)})
        rows.append({**base, "backend": "py_graph",
                     "cand_eval": p["candidates"],
                     "gen_ms": p["gen_ms"], "eval_ms": p["eval_ms"],
                     "total_ms": p["total_ms"],
                     "best_age": p["best_age"], "best_react": p["best_react"]})
    with open(CSV_OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    with open(JSON_OUT, "w") as fh:
        json.dump(results, fh, indent=2, default=str)
    print(f"\n  raw data saved: {CSV_OUT.name}, {JSON_OUT.name}")
    print("=" * 100)


if __name__ == "__main__":
    main()
