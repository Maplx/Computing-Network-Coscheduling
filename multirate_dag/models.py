"""Data model for the multi-rate -> single-rate DAG reproduction.

Reproduces the *system model* of Verucchi et al., "Latency-Aware Generation
of Single-Rate DAGs from Multi-Rate Task Sets" (RTAS 2020), Section III.

The input is a multi-rate periodic task set: each task tau_x is the tuple
(WC_x, BC_x, T_x, D_x). Tasks communicate through *data edges*. The output
is a single-rate DAG (V, E, HP) where V are job instances over one
hyper-period HP = lcm(T_x), and E are job-level precedence constraints.

This module is logic-free (pure containers); the algorithms live in the
sibling modules ``boolean_matrix``, ``dag``, ``generation``, ``latency``
and ``schedulability``.

NOTE: This is a single-platform, *no-networking* model — exactly the
setting of the paper. It is deliberately separate from ``src/`` (the
distributed TSN co-scheduling simulator).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import reduce
from math import gcd
from typing import Dict, List, Optional, Tuple


# ============================================================
# Multi-rate task set (the input)
# ============================================================

@dataclass(frozen=True)
class MultiRateTask:
    """A periodic task tau_x = (WC, BC, T, D), released at t = 0.

    Attributes mirror the paper's tuple (WC_x, BC_x, T_x, D_x):
      wcet : worst-case execution time
      bcet : best-case execution time
      period
      deadline : relative deadline (defaults to period -> implicit deadline)
    """
    name: str
    wcet: float
    bcet: float
    period: float
    deadline: Optional[float] = None  # None -> implicit (== period)

    @property
    def rel_deadline(self) -> float:
        return self.period if self.deadline is None else self.deadline


@dataclass(frozen=True)
class DataEdge:
    """A data dependency producer -> consumer (dashed edge in the paper)."""
    producer: str
    consumer: str


@dataclass(frozen=True)
class PrecedenceEdge:
    """A user-specified precedence constraint between *same-period* tasks.

    Per the paper (Sec. III-A), job tau_{y,b} cannot start until all jobs of
    tau_x released in tau_y's period have completed. Only valid when the two
    tasks share a period.
    """
    before: str
    after: str


@dataclass(frozen=True)
class TaskChain:
    """An effect chain (ordered task names) with optional latency bounds."""
    name: str
    tasks: Tuple[str, ...]
    max_age: Optional[float] = None       # data-age upper bound
    max_reaction: Optional[float] = None  # reaction-time upper bound
    weight: float = 1.0                    # weight in the selection cost fn


# ============================================================
# Single-rate DAG node (a job, plus structural helper nodes)
# ============================================================

# Node kinds used during the 4-stage construction.
KIND_JOB = "job"
KIND_SOURCE = "source"
KIND_SINK = "sink"


@dataclass
class Node:
    """One vertex of the single-rate DAG.

    For job nodes, ``task``/``instance`` identify the job tau_{task,instance}.
    ``offset`` = instance * period, ``abs_deadline`` = offset + rel_deadline.
    Source/sink carry zero execution and frame the hyper-period [0, HP].

    The timing attributes (est/lst/eft/lft) are filled by
    ``dag.SingleRateDAG.compute_timing``.
    """
    node_id: str
    kind: str
    wcet: float
    bcet: float
    task: Optional[str] = None
    instance: Optional[int] = None
    offset: float = 0.0
    abs_deadline: float = 0.0

    # timing attributes (computed)
    est: float = 0.0
    lst: float = 0.0
    eft: float = 0.0
    lft: float = 0.0

    @property
    def is_job(self) -> bool:
        return self.kind == KIND_JOB

    @property
    def label(self) -> str:
        if self.is_job:
            return f"{self.task},{self.instance}"
        return self.node_id


# ============================================================
# Hyper-period helper (exact via integer micro-scaling)
# ============================================================

_SCALE = 1000  # scale to integer "micro-units" so one-decimal periods are exact


def _lcm_int(a: int, b: int) -> int:
    return abs(a * b) // gcd(a, b) if a and b else 0


def hyperperiod(tasks: List[MultiRateTask]) -> float:
    """HP = lcm of all task periods (Sec. III-B)."""
    scaled = [int(round(t.period * _SCALE)) for t in tasks]
    if not scaled:
        return 0.0
    return reduce(_lcm_int, scaled) / _SCALE


__all__ = [
    "MultiRateTask", "DataEdge", "PrecedenceEdge", "TaskChain",
    "Node", "KIND_JOB", "KIND_SOURCE", "KIND_SINK",
    "hyperperiod",
]
