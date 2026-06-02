"""Tests for the graph-algorithm backend (multirate_dag_graph).

Verifies the GraphDAG backend is a faithful drop-in for the matrix
SingleRateDAG (identical results through the whole pipeline and per-operation)
and that the WATERS generator + benchmark helpers behave. Repo root is on
sys.path via tests/conftest.py.
"""

from __future__ import annotations

import pytest

from multirate_dag.dag import SingleRateDAG
from multirate_dag.latency import chain_latencies
from multirate_dag.models import DataEdge, MultiRateTask, TaskChain
from multirate_dag.pipeline import synthesize
from multirate_dag_graph.graph_dag import GraphDAG
from multirate_dag_graph.waters import build_single_dag, generate_taskset

PARAMS = {
    "T0": (7.0, 5.0, 10.0, 10.0),
    "T1": (13.0, 10.0, 30.0, 30.0),
    "T2": (10.0, 8.0, 30.0, 30.0),
}


def _example1():
    tasks = [MultiRateTask(n, *PARAMS[n]) for n in ("T0", "T1", "T2")]
    edges = [DataEdge("T0", "T1"), DataEdge("T1", "T2")]
    chain = TaskChain("T0->T1->T2", ("T0", "T1", "T2"), max_age=50.0)
    return tasks, edges, chain


# ---- whole-pipeline equivalence on the paper's Example 1 ------------------

def test_pipeline_equivalence_example1():
    tasks, edges, chain = _example1()
    m = synthesize(tasks, edges, [chain], 2)
    g = synthesize(tasks, edges, [chain], 2, dag_factory=GraphDAG)
    assert (m.num_generated, m.num_admissible, m.num_schedulable, m.num_feasible) \
        == (g.num_generated, g.num_admissible, g.num_schedulable, g.num_feasible)
    assert m.best_latencies == g.best_latencies
    assert g.best_latencies[chain.name] == pytest.approx((30.0, 50.0))


# ---- per-operation equivalence on WATERS-generated DAGs ------------------

@pytest.mark.parametrize("seed", [1, 2, 3])
def test_backend_equivalence_on_waters(seed):
    pool = [10, 20, 50, 100]
    tasks, edges, chains = generate_taskset(120, pool, num_chains=3, seed=seed)

    mdag = build_single_dag(tasks, edges, SingleRateDAG)
    gdag = build_single_dag(tasks, edges, GraphDAG)

    # cycle
    assert mdag.has_cycle() == gdag.has_cycle()

    # reachability: identical descendant relation on all node pairs
    ids = [n.node_id for n in gdag.nodes]
    for a in ids:
        for b in ids:
            assert mdag.reaches(a, b) == gdag.reaches(a, b)

    # transitive reduction -> identical edge sets
    m2 = build_single_dag(tasks, edges, SingleRateDAG)
    g2 = build_single_dag(tasks, edges, GraphDAG)
    m2.reduce_redundant_edges()
    g2.reduce_redundant_edges()
    assert m2.edges() == g2.edges()

    # longest WCET path
    assert mdag.longest_path_wcet() == pytest.approx(gdag.longest_path_wcet())

    # timing attributes
    mdag.compute_timing()
    gdag.compute_timing()
    for nd in gdag.job_nodes():
        mn = mdag.node(nd.node_id)
        assert (nd.est, nd.lft, nd.eft, nd.lst) == \
            pytest.approx((mn.est, mn.lft, mn.eft, mn.lst))

    # chain latencies
    if chains:
        ml = chain_latencies(mdag, chains)
        gl = chain_latencies(gdag, chains)
        for cn in ml:
            assert gl[cn] == pytest.approx(ml[cn])


# ---- WATERS generator sanity ---------------------------------------------

def test_waters_node_count_control():
    pool = [10, 20, 50, 100]  # HP = 100
    tasks, edges, chains = generate_taskset(200, pool, num_chains=4, seed=7)
    dag = build_single_dag(tasks, edges, GraphDAG)
    n = sum(int(round(dag.hp / t.period)) for t in tasks)
    assert dag.hp == 100.0
    assert n >= 200
    assert len(dag.job_nodes()) == n


def test_waters_periods_within_pool():
    pool = [10, 20, 50]
    tasks, _, _ = generate_taskset(80, pool, seed=5)
    assert all(t.period in pool for t in tasks)
    # one task per pool period is seeded, so the HP is the full lcm
    assert {10.0, 20.0, 50.0}.issubset({t.period for t in tasks})


def test_graph_cycle_detection():
    # build a graph DAG and force a cycle to confirm detection
    tasks, edges, _ = generate_taskset(60, [10, 20], seed=1)
    dag = build_single_dag(tasks, edges, GraphDAG)
    assert not dag.has_cycle()
    ids = [n.node_id for n in dag.job_nodes()]
    dag.add_edge(ids[-1], ids[0])
    dag.add_edge(ids[0], ids[-1])
    assert dag.has_cycle()
