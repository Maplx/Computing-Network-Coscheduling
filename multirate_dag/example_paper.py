"""Reproduce Example 1 of Verucchi et al. (RTAS 2020) and check the published
numbers.

Task set (Sec. V, Example 1):
    T0 = (WC 7, BC 5, T 10, D 10)
    T1 = (WC 13, BC 10, T 30, D 30)
    T2 = (WC 10, BC 8, T 30, D 30)
    data edges: T0 -> T1 -> T2 ;  chain {T0,T1,T2} with max data age < 50

Published results we verify against:
    * adjacency matrix T of Fig. 3c (arrangement A0,1=(1,1,1), A1,2=(1,0,0))
    * transitive reduction Tr of Fig. 3d
    * timing attributes EST/LST/EFT/LFT of Table I
    * longest WCET path v*+WC == 30 (== HP)
    * data age = 30, reaction time = 50
    * schedulable on 2 processors (Fig. 7)

Run:  python -m multirate_dag.example_paper
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from multirate_dag.dag import SingleRateDAG
from multirate_dag.generation import SINK_ID, SOURCE_ID
from multirate_dag.latency import data_age, reaction_time
from multirate_dag.models import KIND_JOB, KIND_SINK, KIND_SOURCE, Node
from multirate_dag.models import DataEdge, MultiRateTask, TaskChain
from multirate_dag.pipeline import synthesize
from multirate_dag.schedulability import format_schedule, schedule_dag

HP = 30.0

# Task parameters (name -> (wc, bc, period, deadline))
PARAMS = {
    "T0": (7.0, 5.0, 10.0, 10.0),
    "T1": (13.0, 10.0, 30.0, 30.0),
    "T2": (10.0, 8.0, 30.0, 30.0),
}

# Expected EST/LST/EFT/LFT from Table I
EXPECTED_TIMING = {
    "T0,0": (0, 0, 5, 7),
    "T0,1": (10, 13, 15, 20),
    "T0,2": (20, 23, 25, 30),
    "T1,0": (5, 7, 15, 20),
    "T2,0": (15, 20, 23, 30),
}


def _job(task: str, k: int) -> Node:
    wc, bc, period, d = PARAMS[task]
    off = k * period
    return Node(node_id=f"{task},{k}", kind=KIND_JOB, wcet=wc, bcet=bc,
                task=task, instance=k, offset=off, abs_deadline=off + d)


def build_fig3_dag() -> SingleRateDAG:
    """The specific DAG of Fig. 3c (arrangement (1,1,1) x (1,0,0)), unreduced."""
    src = Node(SOURCE_ID, KIND_SOURCE, 0.0, 0.0, offset=0.0, abs_deadline=HP)
    snk = Node(SINK_ID, KIND_SINK, 0.0, 0.0, offset=0.0, abs_deadline=HP)
    t00, t01, t02 = _job("T0", 0), _job("T0", 1), _job("T0", 2)
    t10 = _job("T1", 0)
    t20 = _job("T2", 0)
    # order matches the paper's matrices: S, T0,0, T0,1, T0,2, T1,0, T2,0, E
    dag = SingleRateDAG([src, t00, t01, t02, t10, t20, snk], HP)
    for s, d in [
        (SOURCE_ID, "T0,0"), (SOURCE_ID, "T1,0"), (SOURCE_ID, "T2,0"),
        ("T0,0", "T0,1"), ("T0,1", "T0,2"), ("T0,2", SINK_ID),
        ("T1,0", SINK_ID), ("T2,0", SINK_ID),
        ("T0,0", "T1,0"),            # arrangement (1,1,1): pre job of T0 -> T1
        ("T1,0", "T0,2"),            # arrangement (1,1,1): T1 -> post job of T0
        ("T1,0", "T2,0"),            # arrangement (1,0,0): T1 -> T2
    ]:
        dag.add_edge(s, d)
    return dag


def _check(label: str, got, exp) -> bool:
    ok = got == exp
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}: got={got} expected={exp}")
    return ok


def main() -> None:
    ok_all = True
    print("=" * 70)
    print("  Verucchi et al. RTAS'20 - Example 1 reproduction")
    print("=" * 70)

    dag = build_fig3_dag()

    print("\n--- Adjacency matrix T (compare Fig. 3c) ---")
    print(dag.matrix_str())

    print("\n--- Transitive closure D (eq. 6) ---")
    print(dag.matrix_str(dag.closure()))

    dag.reduce_redundant_edges()
    print("\n--- Transitive reduction Tr (compare Fig. 3d) ---")
    print(dag.matrix_str())

    # Timing attributes vs Table I
    dag.compute_timing()
    print("\n--- Timing attributes (compare Table I) ---")
    print(f"  {'job':6s} {'EST':>5} {'LST':>5} {'EFT':>5} {'LFT':>5}")
    for jid, exp in EXPECTED_TIMING.items():
        n = dag.node(jid)
        got = (n.est, n.lst, n.eft, n.lft)
        match = tuple(round(x, 6) for x in got) == tuple(float(e) for e in exp)
        ok_all &= match
        flag = "ok " if match else "ERR"
        print(f"  {jid:6s} {n.est:5g} {n.lst:5g} {n.eft:5g} {n.lft:5g}   "
              f"[{flag} exp {exp}]")

    # Longest WCET path (Sec. V-B): should equal HP = 30
    lp = dag.longest_path_wcet()
    print("\n--- Longest WCET path (eq. 9) ---")
    ok_all &= _check("longest path == HP", round(lp, 6), 30.0)

    # End-to-end latency
    chain = TaskChain(name="T0->T1->T2", tasks=("T0", "T1", "T2"), max_age=50.0)
    age = data_age(dag, chain)
    react = reaction_time(dag, chain)
    print("\n--- End-to-end latency (Sec. VI) ---")
    ok_all &= _check("data age", round(age, 6), 30.0)
    ok_all &= _check("reaction time", round(react, 6), 50.0)

    # Schedulability on 2 cores (Fig. 7)
    print("\n--- Schedulability on 2 processors (compare Fig. 7) ---")
    sched = schedule_dag(dag, 2)
    ok_all &= _check("schedulable on 2 cores", sched.feasible, True)
    print("  " + format_schedule(sched).replace("\n", "\n  "))

    # Full pipeline: generate all candidates and select the best DAG
    print("\n--- Full synthesis pipeline (generate + select) ---")
    tasks = [MultiRateTask(name, *PARAMS[name]) for name in ("T0", "T1", "T2")]
    edges = [DataEdge("T0", "T1"), DataEdge("T1", "T2")]
    res = synthesize(tasks, edges, [chain], num_processors=2)
    print(f"  generated   : {res.num_generated}")
    print(f"  admissible  : {res.num_admissible}")
    print(f"  schedulable : {res.num_schedulable}")
    print(f"  feasible    : {res.num_feasible}")
    print(f"  best score  : {res.best_score:g}")
    for cname, (a, r) in res.best_latencies.items():
        print(f"  best DAG chain {cname}: data_age={a:g}, reaction={r:g}")
    best_age = res.best_latencies.get(chain.name, (None, None))[0]
    ok_all &= _check("best DAG data age <= 50 and achieves 30", best_age, 30.0)

    print("\n" + "=" * 70)
    print(f"  OVERALL: {'ALL CHECKS PASSED' if ok_all else 'SOME CHECKS FAILED'}")
    print("=" * 70)
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
