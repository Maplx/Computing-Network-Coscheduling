"""End-to-end synthesis: task set -> best single-rate DAG (paper Sec. V-VII).

Pipeline:
  1) generate all candidate DAGs (4-stage generation)
  2) prune *inadmissible* ones: cycles, or a WCET longest path > HP (Sec. V-B4)
  3) keep those that are schedulable on p processors (Algorithm 2) AND meet the
     per-chain data-age / reaction-time bounds
  4) among the survivors, pick the DAG minimizing the weighted sum of
     end-to-end latencies over all chains (Sec. VI selection)

Note on the cost direction: the paper phrases selection as optimizing a
"weighted sum of the end-to-end latencies"; since lower data age / reaction is
better (and the evaluation reports the *lowest* latency bound), we minimize
sum_chain weight * (data_age + reaction_time). Override via ``cost_fn``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .dag import SingleRateDAG
from .generation import generate_dags
from .latency import chain_latencies
from .models import DataEdge, MultiRateTask, PrecedenceEdge, TaskChain
from .schedulability import schedule_dag

# chain_name -> (data_age, reaction_time)
LatencyMap = Dict[str, Tuple[float, float]]
CostFn = Callable[[LatencyMap, Sequence[TaskChain]], float]


def default_cost(latencies: LatencyMap, chains: Sequence[TaskChain]) -> float:
    """Weighted sum of (data_age + reaction_time); lower is better."""
    total = 0.0
    for c in chains:
        age, react = latencies.get(c.name, (0.0, 0.0))
        total += c.weight * (age + react)
    return total


@dataclass
class Candidate:
    dag: SingleRateDAG
    latencies: LatencyMap
    schedulable: bool
    meets_constraints: bool
    score: float


@dataclass
class SynthesisResult:
    num_generated: int = 0
    num_admissible: int = 0
    num_schedulable: int = 0
    num_feasible: int = 0  # admissible & schedulable & meets latency bounds
    best: Optional[SingleRateDAG] = None
    best_latencies: LatencyMap = field(default_factory=dict)
    best_score: float = float("inf")
    feasible: bool = False  # True iff `best` meets all constraints
    candidates: List[Candidate] = field(default_factory=list)


def _meets_bounds(latencies: LatencyMap, chains: Sequence[TaskChain]) -> bool:
    for c in chains:
        age, react = latencies.get(c.name, (0.0, 0.0))
        if c.max_age is not None and age > c.max_age + 1e-9:
            return False
        if c.max_reaction is not None and react > c.max_reaction + 1e-9:
            return False
    return True


def synthesize(
    tasks: Sequence[MultiRateTask],
    data_edges: Sequence[DataEdge],
    chains: Sequence[TaskChain],
    num_processors: int,
    *,
    precedence_edges: Sequence[PrecedenceEdge] = (),
    cost_fn: CostFn = default_cost,
    keep_candidates: bool = False,
    dag_factory=None,
    psi0: bool = False,
) -> SynthesisResult:
    """Run the full generation + selection pipeline.

    ``dag_factory`` selects the DAG backend (defaults to the matrix-backed
    ``SingleRateDAG``); pass ``multirate_dag_graph.GraphDAG`` to run the same
    pipeline on the graph-algorithm backend.

    ``psi0=True`` restricts the candidate space to the upstream C++ tool's
    no-parallelism arrangements (q+1 per edge) for a like-for-like comparison.
    """
    chains = list(chains)
    if dag_factory is None:
        from .dag import SingleRateDAG as dag_factory  # default backend
    dags = generate_dags(tasks, data_edges, precedence_edges,
                         dag_factory=dag_factory, psi0=psi0)

    res = SynthesisResult(num_generated=len(dags))
    best_feasible: Optional[Tuple[float, Candidate]] = None
    best_effort: Optional[Tuple[float, Candidate]] = None

    for dag in dags:
        # Stage-4 pruning: structural admissibility
        if dag.has_cycle():
            continue
        if dag.longest_path_wcet() > dag.hp + 1e-9:
            continue
        res.num_admissible += 1

        dag.compute_timing()
        lat = chain_latencies(dag, chains)
        sched = schedule_dag(dag, num_processors).feasible
        if sched:
            res.num_schedulable += 1
        meets = _meets_bounds(lat, chains)
        score = cost_fn(lat, chains)
        cand = Candidate(dag, lat, sched, meets, score)
        if keep_candidates:
            res.candidates.append(cand)

        if sched and meets:
            res.num_feasible += 1
            if best_feasible is None or score < best_feasible[0]:
                best_feasible = (score, cand)
        if sched:
            if best_effort is None or score < best_effort[0]:
                best_effort = (score, cand)

    chosen = best_feasible or best_effort
    if chosen is not None:
        cand = chosen[1]
        res.best = cand.dag
        res.best_latencies = cand.latencies
        res.best_score = cand.score
        res.feasible = best_feasible is not None
    return res


__all__ = [
    "LatencyMap", "CostFn", "default_cost",
    "Candidate", "SynthesisResult", "synthesize",
]
