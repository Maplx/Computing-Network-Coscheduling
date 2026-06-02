"""Graph-algorithm backend + WATERS benchmark for the multirate_dag reproduction.

``GraphDAG`` reimplements the same single-rate-DAG analysis as
``multirate_dag`` (Verucchi et al., RTAS'20) using classic graph algorithms
(Kahn topological sort, topological DP, reverse-topo reachability) instead of
boolean/max-plus matrices, aiming for minimal complexity. It is duck-type
compatible with ``multirate_dag.dag.SingleRateDAG``, so the same pipeline runs
on either backend.

``waters`` generates realistic task sets from the WATERS'15 BOSCH benchmark;
``benchmark`` times the matrix vs graph backends and cross-checks equality.
"""

from .graph_dag import GraphDAG
from .waters import build_single_dag, generate_taskset

__all__ = ["GraphDAG", "generate_taskset", "build_single_dag"]
