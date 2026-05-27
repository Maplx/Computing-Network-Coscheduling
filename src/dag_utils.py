"""Task-DAG utilities: topological sort and chain extraction.

A task-level DAG is given by:
  - a list of Task nodes
  - a list of TaskEdge (producer -> consumer) edges
"""

from __future__ import annotations

from collections import deque
from typing import Dict, Iterable, List, Tuple

from .models import Task, TaskChain, TaskEdge


def _build_adjacency(
    tasks: Iterable[Task], edges: Iterable[TaskEdge]
) -> Tuple[Dict[str, List[str]], Dict[str, List[str]], Dict[str, int]]:
    """Return (successors, predecessors, in_degree)."""
    succ: Dict[str, List[str]] = {t.name: [] for t in tasks}
    pred: Dict[str, List[str]] = {t.name: [] for t in tasks}
    in_deg: Dict[str, int] = {t.name: 0 for t in tasks}
    for e in edges:
        if e.producer not in succ or e.consumer not in succ:
            raise ValueError(f"Edge {e} references unknown task")
        succ[e.producer].append(e.consumer)
        pred[e.consumer].append(e.producer)
        in_deg[e.consumer] += 1
    return succ, pred, in_deg


def topological_task_order(
    tasks: Iterable[Task], edges: Iterable[TaskEdge]
) -> List[str]:
    """Kahn's algorithm. Raises ValueError if the DAG has a cycle."""
    tasks = list(tasks)
    edges = list(edges)
    succ, _pred, in_deg = _build_adjacency(tasks, edges)
    q = deque(n for n, d in in_deg.items() if d == 0)
    order: List[str] = []
    while q:
        n = q.popleft()
        order.append(n)
        for s in succ[n]:
            in_deg[s] -= 1
            if in_deg[s] == 0:
                q.append(s)
    if len(order) != len(tasks):
        raise ValueError("Task graph has a cycle")
    return order


def edges_in_topo_order(
    tasks: Iterable[Task], edges: Iterable[TaskEdge]
) -> List[TaskEdge]:
    """Edges sorted so producer's topo index precedes consumer's."""
    tasks = list(tasks)
    edges = list(edges)
    idx = {n: i for i, n in enumerate(topological_task_order(tasks, edges))}
    return sorted(edges, key=lambda e: (idx[e.producer], idx[e.consumer]))


def extract_task_chains(
    tasks: Iterable[Task], edges: Iterable[TaskEdge]
) -> List[TaskChain]:
    """All simple source -> sink paths in the DAG."""
    tasks = list(tasks)
    edges = list(edges)
    succ, _pred, in_deg = _build_adjacency(tasks, edges)
    sources = [n for n, d in in_deg.items() if d == 0]
    sinks = [n for n in succ if not succ[n]]

    chains: List[TaskChain] = []

    def dfs(node: str, path: List[str]) -> None:
        if node in sinks:
            chains.append(
                TaskChain(name=" -> ".join(path), tasks=tuple(path))
            )
            return
        for nxt in succ[node]:
            dfs(nxt, path + [nxt])

    for s in sources:
        dfs(s, [s])

    return chains
