"""Reproduction of Verucchi et al., "Latency-Aware Generation of Single-Rate
DAGs from Multi-Rate Task Sets" (RTAS 2020).

Single multi-core platform, no networking — a faithful, self-contained port of
the paper's method (the original C++ tool is at
https://github.com/mive93/multi-rate-DAG). Kept separate from ``src/`` (the
distributed TSN co-scheduling simulator).

Public API:
    from multirate_dag import (
        MultiRateTask, DataEdge, PrecedenceEdge, TaskChain,
        generate_dags, synthesize,
        data_age, reaction_time, chain_latencies,
        schedule_dag, is_schedulable,
    )
"""

from .boolean_matrix import (
    transitive_closure,
    transitive_reduction,
    has_cycle,
    longest_path_values,
)
from .dag import SingleRateDAG
from .generation import arrangements, generate_dags
from .latency import chain_latencies, data_age, find_reactions, reaction_time
from .models import (
    DataEdge,
    MultiRateTask,
    Node,
    PrecedenceEdge,
    TaskChain,
    hyperperiod,
)
from .pipeline import SynthesisResult, default_cost, synthesize
from .schedulability import (
    ScheduleResult,
    format_schedule,
    is_schedulable,
    schedule_dag,
)

__all__ = [
    "MultiRateTask", "DataEdge", "PrecedenceEdge", "TaskChain", "Node",
    "hyperperiod",
    "SingleRateDAG",
    "transitive_closure", "transitive_reduction", "has_cycle",
    "longest_path_values",
    "arrangements", "generate_dags",
    "find_reactions", "data_age", "reaction_time", "chain_latencies",
    "schedule_dag", "is_schedulable", "ScheduleResult", "format_schedule",
    "synthesize", "SynthesisResult", "default_cost",
]
