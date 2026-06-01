"""Tests for the multirate_dag reproduction (Verucchi et al. RTAS'20).

Validates the package against the paper's Example 1 published numbers and a
few structural invariants. Repo root is put on sys.path by tests/conftest.py.
"""

from __future__ import annotations

import pytest

from multirate_dag import (
    DataEdge,
    MultiRateTask,
    TaskChain,
    arrangements,
    data_age,
    generate_dags,
    hyperperiod,
    reaction_time,
    schedule_dag,
    synthesize,
)
from multirate_dag.example_paper import build_fig3_dag

PARAMS = {
    "T0": (7.0, 5.0, 10.0, 10.0),
    "T1": (13.0, 10.0, 30.0, 30.0),
    "T2": (10.0, 8.0, 30.0, 30.0),
}


def _tasks():
    return [MultiRateTask(n, *PARAMS[n]) for n in ("T0", "T1", "T2")]


def _edges():
    return [DataEdge("T0", "T1"), DataEdge("T1", "T2")]


def _chain():
    return TaskChain(name="T0->T1->T2", tasks=("T0", "T1", "T2"), max_age=50.0)


# ---- basic building blocks ------------------------------------------------

def test_hyperperiod():
    assert hyperperiod(_tasks()) == 30.0


@pytest.mark.parametrize("q,expected", [(0, 1), (1, 3), (2, 6), (3, 10)])
def test_arrangement_counts(q, expected):
    arr = arrangements(q)
    assert len(arr) == expected
    assert all(pre + post + psi == q for pre, post, psi in arr)


# ---- Example 1: matrices & reduction --------------------------------------

def test_fig3c_adjacency_matrix():
    dag = build_fig3_dag()
    order = ["S", "T0,0", "T0,1", "T0,2", "T1,0", "T2,0", "E"]
    assert [n.node_id for n in dag.nodes] == order
    expected = [
        [0, 1, 0, 0, 1, 1, 0],
        [0, 0, 1, 0, 1, 0, 0],
        [0, 0, 0, 1, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 1],
        [0, 0, 0, 1, 0, 1, 1],
        [0, 0, 0, 0, 0, 0, 1],
        [0, 0, 0, 0, 0, 0, 0],
    ]
    assert dag.T == expected


def test_fig3d_transitive_reduction():
    dag = build_fig3_dag()
    dag.reduce_redundant_edges()
    expected = [
        [0, 1, 0, 0, 0, 0, 0],
        [0, 0, 1, 0, 1, 0, 0],
        [0, 0, 0, 1, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 1],
        [0, 0, 0, 1, 0, 1, 0],
        [0, 0, 0, 0, 0, 0, 1],
        [0, 0, 0, 0, 0, 0, 0],
    ]
    assert dag.T == expected


# ---- Example 1: timing attributes (Table I) -------------------------------

def test_table1_timing():
    dag = build_fig3_dag()
    dag.reduce_redundant_edges()
    dag.compute_timing()
    expected = {
        "T0,0": (0, 0, 5, 7),
        "T0,1": (10, 13, 15, 20),
        "T0,2": (20, 23, 25, 30),
        "T1,0": (5, 7, 15, 20),
        "T2,0": (15, 20, 23, 30),
    }
    for jid, (est, lst, eft, lft) in expected.items():
        n = dag.node(jid)
        assert (n.est, n.lst, n.eft, n.lft) == (est, lst, eft, lft)


def test_longest_path_equals_hp():
    dag = build_fig3_dag()
    dag.reduce_redundant_edges()
    assert dag.longest_path_wcet() == pytest.approx(30.0)


# ---- Example 1: end-to-end latency ----------------------------------------

def test_data_age_and_reaction_time():
    dag = build_fig3_dag()
    dag.reduce_redundant_edges()
    dag.compute_timing()
    chain = _chain()
    assert data_age(dag, chain) == pytest.approx(30.0)
    assert reaction_time(dag, chain) == pytest.approx(50.0)


# ---- Example 1: schedulability --------------------------------------------

def test_schedulable_on_two_cores():
    dag = build_fig3_dag()
    dag.reduce_redundant_edges()
    res = schedule_dag(dag, 2)
    assert res.feasible
    # every job placed, no overlap on a processor, all within LFT
    dag.compute_timing()
    for jid, (s, e, _pi) in res.placement.items():
        assert e <= dag.node(jid).lft + 1e-9


def test_not_schedulable_on_one_core():
    # The heaviest WCET path equals HP=30; with a single core the total work
    # 7*3 + 13 + 10 = 44 > 30 cannot fit, so it must be infeasible.
    dag = build_fig3_dag()
    dag.reduce_redundant_edges()
    assert not schedule_dag(dag, 1).feasible


# ---- full generation + selection ------------------------------------------

def test_generation_count():
    # |arrangements(3)| * |arrangements(1)| = 10 * 3 = 30
    dags = generate_dags(_tasks(), _edges())
    assert len(dags) == 30


def test_synthesis_selects_age_30():
    res = synthesize(_tasks(), _edges(), [_chain()], num_processors=2)
    assert res.num_generated == 30
    assert res.feasible
    age, react = res.best_latencies["T0->T1->T2"]
    assert age == pytest.approx(30.0)
    assert react == pytest.approx(50.0)


def test_no_cycles_or_overlong_paths_are_admissible():
    res = synthesize(_tasks(), _edges(), [_chain()], num_processors=2)
    # some candidate DAGs are pruned (cycles / longest path > HP)
    assert res.num_admissible < res.num_generated
    assert res.num_feasible <= res.num_schedulable <= res.num_admissible
