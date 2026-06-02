"""4-Stage DAG generation (paper Sec. V).

Converts a multi-rate task set into a *set* of candidate single-rate DAGs:

  1) Replication   - one job per (task, instance) in the hyper-period; chain
                     edges between successive jobs of the same task; source ->
                     first job of each task; last job -> sink. Each job gets an
                     offset (instance * period) and absolute deadline.
  2) Synchronization - the paper inserts sync/dummy nodes to pin each job into
                     its [offset, offset + D] window. Here that window is
                     carried directly on the node (Node.offset / abs_deadline)
                     and enforced by SingleRateDAG.compute_timing, which is
                     equivalent for all timing attributes (see dag.py).
  3) Permutation   - for every data edge, enumerate the *job arrangements*
                     A(pre, post, psi): how many jobs of the faster task run
                     before / parallel-to / after each job of the slower task.
                     Each combination across edges is one candidate DAG.
  4) Reduction     - transitive reduction removes redundant edges.

Permutation-space reduction (Sec. V-B): only *homogeneous* arrangements are
generated (the same per-super-period arrangement is repeated), which the paper
proves dominates heterogeneous ones for latency variability.

Harmonic period pairs (Ts % Tf == 0) are reproduced exactly. For non-harmonic
pairs the interacting fast jobs of each slow job are found by activation-window
overlap (eqs. 11-12) and any extra fast job (the q vs q+1 case) is absorbed
into the parallel bucket -- a deterministic homogeneous policy. This is a
documented simplification of the paper's full non-harmonic enumeration.
"""

from __future__ import annotations

from itertools import product
from typing import Dict, List, Sequence, Tuple

from .dag import SingleRateDAG
from .models import (
    KIND_JOB,
    KIND_SINK,
    KIND_SOURCE,
    DataEdge,
    MultiRateTask,
    Node,
    PrecedenceEdge,
    TaskChain,
    hyperperiod,
)

SOURCE_ID = "S"
SINK_ID = "E"


# ------------------------------------------------------------
# Stage 1: replication (build the immutable node set + base edges)
# ------------------------------------------------------------

def _build_base(
    tasks: Sequence[MultiRateTask], hp: float
) -> Tuple[List[Node], List[Tuple[str, str]], Dict[str, List[Node]]]:
    nodes: List[Node] = [
        Node(node_id=SOURCE_ID, kind=KIND_SOURCE, wcet=0.0, bcet=0.0,
             offset=0.0, abs_deadline=hp),
        Node(node_id=SINK_ID, kind=KIND_SINK, wcet=0.0, bcet=0.0,
             offset=0.0, abs_deadline=hp),
    ]
    jobs_by_task: Dict[str, List[Node]] = {}
    base_edges: List[Tuple[str, str]] = []

    for task in tasks:
        n_jobs = int(round(hp / task.period))
        task_jobs: List[Node] = []
        for k in range(n_jobs):
            off = k * task.period
            node = Node(
                node_id=f"{task.name},{k}",
                kind=KIND_JOB,
                wcet=task.wcet,
                bcet=task.bcet,
                task=task.name,
                instance=k,
                offset=off,
                abs_deadline=off + task.rel_deadline,
            )
            nodes.append(node)
            task_jobs.append(node)
        jobs_by_task[task.name] = task_jobs

        # successive jobs of the same task run sequentially (replication edges)
        for a in range(n_jobs - 1):
            base_edges.append((task_jobs[a].node_id, task_jobs[a + 1].node_id))
        # source -> first job; last job -> sink
        if task_jobs:
            base_edges.append((SOURCE_ID, task_jobs[0].node_id))
            base_edges.append((task_jobs[-1].node_id, SINK_ID))

    return nodes, base_edges, jobs_by_task


# ------------------------------------------------------------
# Stage 3 helpers: job arrangements
# ------------------------------------------------------------

def arrangements(q: int, psi0: bool = False) -> List[Tuple[int, int, int]]:
    """Job arrangements (pre, post, psi) with pre + post + psi == q.

    psi0=False (default, faithful to paper eq. 13/14): enumerate ALL splits,
    including parallel jobs (psi > 0). Count = sum_{psi=0..q}(q+1-psi) =
    (q+1)(q+2)/2  (q=3 -> 10, q=1 -> 3).

    psi0=True (matches the upstream C++ code, MultiEdge.cpp): NO parallelism --
    every fast job is forced strictly before or after the slow job. Only psi=0
    splits, so count = q+1. This lets us align the candidate space with the
    upstream tool, which never enumerates parallel arrangements.
    """
    out: List[Tuple[int, int, int]] = []
    psi_values = [0] if psi0 else range(q + 1)
    for psi in psi_values:
        rest = q - psi
        for pre in range(rest + 1):
            post = rest - pre
            out.append((pre, post, psi))
    return out


def _interaction_groups(
    fast_jobs: List[Node], slow_jobs: List[Node], tf: float, ts: float
) -> List[List[Node]]:
    """For each slow job, the fast jobs whose activation window overlaps it.

    Overlap: [o_f, o_f + Tf) intersects [o_s, o_s + Ts). This realizes eqs.
    11-12 (first/last interacting fast job). Harmonic pairs give a constant
    group size q; non-harmonic give q or q+1.
    """
    groups: List[List[Node]] = []
    for s in slow_jobs:
        os_, oe_ = s.offset, s.offset + ts
        g = [f for f in fast_jobs if f.offset < oe_ - 1e-12 and f.offset + tf > os_ + 1e-12]
        g.sort(key=lambda n: n.offset)
        groups.append(g)
    return groups


def _edge_choices_for_data_edge(
    edge: DataEdge,
    tasks_by_name: Dict[str, MultiRateTask],
    jobs_by_task: Dict[str, List[Node]],
    psi0: bool = False,
) -> List[List[Tuple[str, str]]]:
    """Return one edge-list per homogeneous arrangement of this data edge."""
    tp = tasks_by_name[edge.producer].period
    tc = tasks_by_name[edge.consumer].period

    # faster task (more jobs) carries the (pre/post/psi) arrangement
    if tp <= tc:
        fast_name, slow_name = edge.producer, edge.consumer
    else:
        fast_name, slow_name = edge.consumer, edge.producer
    tf = tasks_by_name[fast_name].period
    ts = tasks_by_name[slow_name].period

    fast_jobs = sorted(jobs_by_task[fast_name], key=lambda n: n.offset)
    slow_jobs = sorted(jobs_by_task[slow_name], key=lambda n: n.offset)

    groups = _interaction_groups(fast_jobs, slow_jobs, tf, ts)
    q = min((len(g) for g in groups if g), default=0)
    if q == 0:
        # No interaction (shouldn't happen for a real data edge) -> no edges.
        return [[]]

    choices: List[List[Tuple[str, str]]] = []
    for pre, post, psi in arrangements(q, psi0=psi0):
        elist: List[Tuple[str, str]] = []
        for s_node, g in zip(slow_jobs, groups):
            if not g:
                continue
            before = g[:pre]
            after = g[len(g) - post:] if post > 0 else []
            # middle (incl. any q+1 extra job) stays parallel -> no edge
            for f in before:
                elist.append((f.node_id, s_node.node_id))
            for f in after:
                elist.append((s_node.node_id, f.node_id))
        choices.append(elist)
    return choices


def _precedence_edges(
    pc: PrecedenceEdge,
    tasks_by_name: Dict[str, MultiRateTask],
    jobs_by_task: Dict[str, List[Node]],
) -> List[Tuple[str, str]]:
    """Fixed same-period precedence: tau_before,k -> tau_after,k for all k."""
    tb = tasks_by_name[pc.before].period
    ta = tasks_by_name[pc.after].period
    if abs(tb - ta) > 1e-9:
        raise ValueError(
            f"Precedence edge {pc.before}->{pc.after} requires equal periods"
        )
    before_jobs = sorted(jobs_by_task[pc.before], key=lambda n: n.instance)
    after_jobs = sorted(jobs_by_task[pc.after], key=lambda n: n.instance)
    return [(b.node_id, a.node_id) for b, a in zip(before_jobs, after_jobs)]


# ------------------------------------------------------------
# Public API
# ------------------------------------------------------------

def _clone_nodes(nodes: List[Node]) -> List[Node]:
    return [
        Node(
            node_id=n.node_id, kind=n.kind, wcet=n.wcet, bcet=n.bcet,
            task=n.task, instance=n.instance, offset=n.offset,
            abs_deadline=n.abs_deadline,
        )
        for n in nodes
    ]


def generate_dags(
    tasks: Sequence[MultiRateTask],
    data_edges: Sequence[DataEdge],
    precedence_edges: Sequence[PrecedenceEdge] = (),
    *,
    reduce_edges: bool = True,
    dag_factory=SingleRateDAG,
    psi0: bool = False,
) -> List:
    """Generate every candidate single-rate DAG (Stages 1-4).

    The number of DAGs is the product over data edges of the per-edge
    arrangement count. Cyclic / over-long DAGs are NOT pruned here -- use
    ``pipeline.synthesize`` (or filter on ``dag.has_cycle`` /
    ``dag.longest_path_wcet`` yourself) so that pruning policy stays separate
    from generation.

    ``dag_factory(nodes, hp)`` builds each DAG; defaults to the matrix-backed
    ``SingleRateDAG`` but any duck-compatible backend works (e.g. the
    adjacency-list ``multirate_dag_graph.GraphDAG``), so the identical pipeline
    can be run on either implementation.

    ``psi0=True`` restricts arrangements to the no-parallelism family the
    upstream C++ code uses (q+1 per edge instead of (q+1)(q+2)/2), so the
    candidate space matches the upstream tool for a like-for-like comparison.
    """
    tasks = list(tasks)
    tasks_by_name = {t.name: t for t in tasks}
    hp = hyperperiod(tasks)

    base_nodes, base_edges, jobs_by_task = _build_base(tasks, hp)

    # fixed precedence edges
    fixed_edges: List[Tuple[str, str]] = list(base_edges)
    for pc in precedence_edges:
        fixed_edges.extend(_precedence_edges(pc, tasks_by_name, jobs_by_task))

    # per-data-edge arrangement choices
    per_edge_choices: List[List[List[Tuple[str, str]]]] = [
        _edge_choices_for_data_edge(e, tasks_by_name, jobs_by_task, psi0=psi0)
        for e in data_edges
    ]

    dags: List = []
    combos = product(*per_edge_choices) if per_edge_choices else [()]
    for combo in combos:
        nodes = _clone_nodes(base_nodes)
        dag = dag_factory(nodes, hp)
        for s, d in fixed_edges:
            dag.add_edge(s, d)
        for elist in combo:
            for s, d in elist:
                if not dag.has_edge(s, d):
                    dag.add_edge(s, d)
        if reduce_edges and not dag.has_cycle():
            dag.reduce_redundant_edges()
        dags.append(dag)
    return dags


__all__ = [
    "SOURCE_ID", "SINK_ID",
    "arrangements", "generate_dags",
]
