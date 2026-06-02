"""End-to-end "find the optimal DAG": upstream C++ vs our Python graph backend.

Both tools run their FULL pipeline (generate candidate DAGs -> evaluate latency
+ schedulability -> pick the best) on the SAME WATERS task set, timed and split
into generation vs evaluation:

  * C++          : synth.exe -- upstream tool as designed (createDAGs ->
                   getLatencyInfo + scheduleDAG -> select). Inherently uses the
                   no-parallelism (psi=0) arrangement family (q+1 per edge).
  * Python psi0  : our pipeline with psi0=True -> SAME candidate space as C++
                   (apples-to-apples). Graph-algorithm backend.
  * Python full  : our pipeline with the paper's full arrangements
                   ((q+1)(q+2)/2 per edge) -- reference, explores more candidates.

Execution times are scaled so per-task utilisation stays low (else the upstream
generator aborts on combined utilisation > 1); scaling is identical for all.

Raw results are written to results_endtoend.{csv,json} so tables/plots can be
regenerated without re-running. Build synth.exe first (build.sh), then:

    python cpp_benchmark/synth_compare.py
"""

from __future__ import annotations

import csv
import dataclasses
import json
import subprocess
import sys
import time
from functools import reduce
from math import gcd
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from multirate_dag.generation import generate_dags
from multirate_dag.latency import chain_latencies
from multirate_dag.models import hyperperiod
from multirate_dag.schedulability import schedule_dag
from multirate_dag_graph.graph_dag import GraphDAG
from multirate_dag_graph.waters import generate_taskset

SYNTH_EXE = _HERE / "synth.exe"
TS_FILE = _HERE / "_taskset.txt"
CSV_OUT = _HERE / "results_endtoend.csv"
JSON_OUT = _HERE / "results_endtoend.json"

FULL_CANDIDATE_CAP = 4000   # skip Python "full" mode above this many candidates
CPP_CANDIDATE_CAP = 30000   # skip a whole config if the psi0 space is huge
_KNOWN = {"dags", "schedulable", "feasible", "build_ms", "gen_ms",
          "eval_ms", "total_ms", "best_cost", "best_age", "best_react"}

# Fixed period set (HP=20); end-to-end size grows by ADDING TASKS (bigger DAGs),
# NOT by changing periods. #chains is kept small/fixed so the candidate count
# stays modest while the per-DAG node count scales with the number of tasks.
FIXED_POOL = [5, 10, 20]
# (name, num_tasks, #chains, seed). 1 chain (>=2 periods) keeps the candidate
# count small so per-DAG node size is the thing that scales with #tasks.
CONFIGS = [
    ("t20",   20,  1, 1),
    ("t60",   60,  1, 2),
    ("t120",  120, 1, 3),
    ("t200",  200, 1, 4),
    ("t300",  300, 1, 5),
]


# ---- helpers --------------------------------------------------------------

def scale_utilization(tasks, nproc, target_frac=0.6):
    """Scale WCET/BCET so TOTAL utilisation stays ~target_frac * nproc.

    Capping per-task util isn't enough: adding tasks pushes the total past the
    number of cores and nothing is schedulable. Scaling by total util keeps the
    set schedulable as the task count grows (each task just gets tinier WCET;
    latency is period-dominated so it stays meaningful)."""
    total = sum(t.wcet / t.period for t in tasks)
    cap = target_frac * nproc
    if total <= cap or total == 0:
        return tasks
    s = cap / total
    return [dataclasses.replace(t, wcet=t.wcet * s, bcet=t.bcet * s) for t in tasks]


def edge_qs(tasks, edges):
    per = {t.name: t.period for t in tasks}
    return [round(max(per[e.producer], per[e.consumer]) / min(per[e.producer], per[e.consumer]))
            for e in edges]


def analytic_candidates(qs, psi0):
    prod = 1
    for q in qs:
        prod *= (q + 1) if psi0 else (q + 1) * (q + 2) // 2
    return prod


def export_taskset(tasks, edges, chains, nproc, path: Path, prec_edges=()) -> None:
    idx = {t.name: i for i, t in enumerate(tasks)}
    lines = [f"{len(tasks)} {nproc}"]
    for t in tasks:
        lines.append(f"{int(t.period)} {t.wcet} {t.bcet}")
    lines.append(str(len(edges)))
    for e in edges:
        lines.append(f"{idx[e.producer]} {idx[e.consumer]}")
    lines.append(str(len(prec_edges)))      # same-period precedence edges
    for p in prec_edges:
        lines.append(f"{idx[p.before]} {idx[p.after]}")
    lines.append(str(len(chains)))
    for c in chains:
        ids = [idx[t] for t in c.tasks]
        age = c.max_age if c.max_age is not None else 1e9
        react = c.max_reaction if c.max_reaction is not None else 1e9
        lines.append(f"{len(ids)} {age} {react} " + " ".join(map(str, ids)))
    path.write_text("\n".join(lines))


def run_cpp(path: Path) -> dict:
    proc = subprocess.run([str(SYNTH_EXE), str(path)], capture_output=True, text=True)
    out = {}
    for line in proc.stdout.splitlines():
        if line.endswith("Permutations available"):
            out["generated"] = float(line.split()[0])   # candidate space before pruning
            continue
        k, _, v = line.partition(" ")
        if k in _KNOWN:
            out[k] = float(v)
    return out


def run_python(tasks, edges, chains, nproc, psi0):
    """Our pipeline with gen/eval timing split (graph backend)."""
    t0 = time.perf_counter()
    dags = generate_dags(tasks, edges, dag_factory=GraphDAG, psi0=psi0)
    gen_ms = (time.perf_counter() - t0) * 1e3

    t1 = time.perf_counter()
    best = float("inf"); best_lat = {}; adm = 0; sch = 0; feas = 0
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
        if s and meets:
            feas += 1
            if score < best:
                best = score; best_lat = lat
    eval_ms = (time.perf_counter() - t1) * 1e3
    best_age = sum(best_lat[c.name][0] for c in chains) if best_lat else -1.0
    best_react = sum(best_lat[c.name][1] for c in chains) if best_lat else -1.0
    return {
        "candidates": len(dags), "admissible": adm, "schedulable": sch,
        "feasible": feas, "gen_ms": gen_ms, "eval_ms": eval_ms,
        "total_ms": gen_ms + eval_ms,
        "best_score": (best if best < float("inf") else -1.0),
        "best_age": best_age, "best_react": best_react,
    }


# ---- driver ---------------------------------------------------------------

def run_config(name, num_tasks, num_chains, seed, nproc=4):
    pool = FIXED_POOL
    tasks, edges, chains = generate_taskset(num_tasks=num_tasks, period_pool=pool,
                                            num_chains=num_chains, min_chain_periods=2,
                                            seed=seed)
    tasks = scale_utilization(tasks, nproc)
    if not chains or not edges:
        return None
    hp = hyperperiod(tasks)
    qs = edge_qs(tasks, edges)
    n_psi0 = analytic_candidates(qs, psi0=True)
    n_full = analytic_candidates(qs, psi0=False)
    nodes = sum(int(round(hp / t.period)) for t in tasks)
    if n_psi0 > CPP_CANDIDATE_CAP:
        return {"skip": f"psi0 candidates {n_psi0} > cap"}

    export_taskset(tasks, edges, chains, nproc, TS_FILE)
    cpp = run_cpp(TS_FILE)
    py0 = run_python(tasks, edges, chains, nproc, psi0=True)
    pyf = (run_python(tasks, edges, chains, nproc, psi0=False)
           if n_full <= FULL_CANDIDATE_CAP else None)

    return {
        "name": name, "pool": pool, "hp": hp, "tasks": len(tasks),
        "edges": len(edges), "chains": len(chains), "nodes": nodes,
        "edge_qs": qs, "cand_psi0": n_psi0, "cand_full": n_full,
        "cpp": cpp, "py_psi0": py0, "py_full": pyf,
    }


def to_rows(r):
    """Flatten one config result into CSV rows (one per backend)."""
    base = {k: r[k] for k in ("name", "hp", "tasks", "edges", "chains", "nodes")}
    base["pool"] = "|".join(map(str, r["pool"]))
    base["edge_qs"] = "|".join(map(str, r["edge_qs"]))
    rows = []
    c = r["cpp"]
    rows.append({**base, "backend": "cpp", "arrangement": "psi0",
                 "candidates": int(c.get("generated", c.get("dags", -1))),
                 "feasible": int(c.get("feasible", -1)),
                 "gen_ms": c.get("gen_ms", -1), "eval_ms": c.get("eval_ms", -1),
                 "total_ms": c.get("total_ms", -1), "best_cost": c.get("best_cost", -1),
                 "best_age": c.get("best_age", -1), "best_react": c.get("best_react", -1)})
    p = r["py_psi0"]
    rows.append({**base, "backend": "py_graph", "arrangement": "psi0",
                 "candidates": p["candidates"], "feasible": p["feasible"],
                 "gen_ms": p["gen_ms"], "eval_ms": p["eval_ms"],
                 "total_ms": p["total_ms"], "best_cost": p["best_score"],
                 "best_age": p["best_age"], "best_react": p["best_react"]})
    if r["py_full"]:
        f = r["py_full"]
        rows.append({**base, "backend": "py_graph", "arrangement": "full",
                     "candidates": f["candidates"], "feasible": f["feasible"],
                     "gen_ms": f["gen_ms"], "eval_ms": f["eval_ms"],
                     "total_ms": f["total_ms"], "best_cost": f["best_score"],
                     "best_age": f["best_age"], "best_react": f["best_react"]})
    return rows


def main() -> None:
    if not SYNTH_EXE.exists():
        print(f"synth.exe not found at {SYNTH_EXE} -- run build.sh first.")
        sys.exit(1)

    results = []
    for cfg in CONFIGS:
        r = run_config(*cfg)
        if r is None or "skip" in (r or {}):
            print(f"[skip] {cfg[0]}: {r.get('skip') if r else 'no edges/chains'}")
            continue
        results.append(r)

    # ---- console table ----
    print("\n" + "=" * 92)
    print("  END-TO-END 'find optimal DAG' on the SAME candidate space "
          "(matrix = upstream C++, graph = ours)")
    print("=" * 92)
    print(f"  {'config':9} {'tasks':>6} {'edges':>6} {'candidates':>11} "
          f"{'matrix(ms)':>11} {'graph(ms)':>10} {'graph speedup':>14}")
    print("  " + "-" * 88)
    for r in results:
        cand = int(r["cpp"].get("generated", r["cpp"].get("dags")))
        matrix_ms = r["cpp"].get("total_ms", 0.0)
        graph_ms = r["py_psi0"]["total_ms"]
        speedup = (matrix_ms / graph_ms) if graph_ms else 0.0
        print(f"  {r['name']:9} {r['tasks']:>6} {r['edges']:>6} {cand:>11} "
              f"{matrix_ms:>11.2f} {graph_ms:>10.2f} {speedup:>12.2f}x")
    print("  " + "-" * 88)
    print("  graph speedup = matrix time / graph time   "
          "(>1 = graph faster, <1 = matrix faster)")

    # ---- best-DAG latency table (data age + reaction time) ----
    print("\n" + "=" * 92)
    print("  BEST-DAG end-to-end latency: data age & reaction time "
          "(summed over chains, scaled units)")
    print("=" * 92)
    print(f"  {'config':9} | {'matrix age':>11} {'graph age':>10} | "
          f"{'matrix react':>13} {'graph react':>12} | {'same?':>6}")
    print("  " + "-" * 80)
    for r in results:
        ma = r["cpp"].get("best_age", -1.0)
        ga = r["py_psi0"].get("best_age", -1.0)
        mr = r["cpp"].get("best_react", -1.0)
        gr = r["py_psi0"].get("best_react", -1.0)
        same = (abs(ma - ga) < 1e-3 and abs(mr - gr) < 1e-3)
        print(f"  {r['name']:9} | {ma:>11.3f} {ga:>10.3f} | "
              f"{mr:>13.3f} {gr:>12.3f} | {'YES' if same else 'NO':>6}")
    print("  " + "-" * 80)

    # ---- save raw data ----
    flat = [row for r in results for row in to_rows(r)]
    if flat:
        with open(CSV_OUT, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(flat[0].keys()))
            w.writeheader()
            w.writerows(flat)
    with open(JSON_OUT, "w") as fh:
        json.dump(results, fh, indent=2, default=str)
    print("\n" + "=" * 100)
    print(f"  raw data saved: {CSV_OUT.name} ({len(flat)} rows), {JSON_OUT.name}")
    print("=" * 100)


if __name__ == "__main__":
    main()
