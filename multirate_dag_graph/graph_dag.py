"""GraphDAG: the same single-rate-DAG analysis as multirate_dag, but built on
classic graph algorithms instead of boolean/max-plus matrices.

It is **duck-type compatible** with ``multirate_dag.dag.SingleRateDAG`` for
every method the shared pipeline uses (generation / latency / schedulability /
pipeline), so the identical Verucchi-et-al. pipeline runs on either backend.
The point is to compare *minimal-complexity* graph algorithms against the
matrix formulation:

  operation            matrix version (multirate_dag)      this file (graph)
  -------------------  ---------------------------------   -----------------------------
  cycle detection      (T|I)^n state propagation, ~O(n^3)  Kahn topo sort,      O(V+E)
  reachability         (T|I)^n & ~I,        O(n^3 log n)   reverse-topo union,  O(V*E)
  transitive reduction T & ~(T*D),          O(n^3)         per-node desc test,  O(V*E)
  longest WCET path    maxProduct fixpoint, O(n^3)         topo DP,             O(V+E)
  EST/LST/EFT/LFT      fixpoint iteration,  O(n*(V+E))     topo fwd/bwd pass,   O(V+E)
"""

from __future__ import annotations

from collections import deque
from typing import Dict, List, Optional, Set

from multirate_dag.models import Node


class GraphDAG:
    """Adjacency-list DAG with O(V+E)-class graph algorithms (no matrices)."""

    def __init__(self, nodes: List[Node], hp: float):
        self.nodes: List[Node] = nodes
        self.hp: float = hp
        self.index: Dict[str, int] = {n.node_id: i for i, n in enumerate(nodes)}
        self._succ: Dict[str, Set[str]] = {n.node_id: set() for n in nodes}
        self._pred: Dict[str, Set[str]] = {n.node_id: set() for n in nodes}
        self._topo: Optional[List[str]] = None
        self._desc: Optional[Dict[str, Set[str]]] = None

    # ---- structure ------------------------------------------------------

    def _invalidate(self) -> None:
        self._topo = None
        self._desc = None

    def clear_cache(self) -> None:
        """Drop cached topo order / descendants (for re-timing recomputation)."""
        self._topo = None
        self._desc = None

    def add_edge(self, src_id: str, dst_id: str) -> None:
        if dst_id not in self._succ[src_id]:
            self._succ[src_id].add(dst_id)
            self._pred[dst_id].add(src_id)
            self._invalidate()

    def has_edge(self, src_id: str, dst_id: str) -> bool:
        return dst_id in self._succ[src_id]

    def successors(self, node_id: str) -> List[str]:
        return list(self._succ[node_id])

    def predecessors(self, node_id: str) -> List[str]:
        return list(self._pred[node_id])

    def node(self, node_id: str) -> Node:
        return self.nodes[self.index[node_id]]

    def job_nodes(self) -> List[Node]:
        return [n for n in self.nodes if n.is_job]

    def edges(self) -> Set:
        return {(s, d) for s, ds in self._succ.items() for d in ds}

    # ---- topological order (Kahn's algorithm), O(V+E) -------------------

    def _topo_order(self) -> Optional[List[str]]:
        if self._topo is not None:
            return self._topo
        indeg = {nid: len(self._pred[nid]) for nid in self._succ}
        q = deque(nid for nid, d in indeg.items() if d == 0)
        order: List[str] = []
        while q:
            u = q.popleft()
            order.append(u)
            for v in self._succ[u]:
                indeg[v] -= 1
                if indeg[v] == 0:
                    q.append(v)
        if len(order) != len(self.nodes):
            return None  # a cycle leaves some nodes with indegree > 0 forever
        self._topo = order
        return order

    def has_cycle(self) -> bool:
        return self._topo_order() is None

    # ---- reachability (descendants), reverse-topo union -----------------

    def _descendants(self) -> Dict[str, Set[str]]:
        if self._desc is not None:
            return self._desc
        order = self._topo_order()
        desc: Dict[str, Set[str]] = {}
        if order is not None:
            # process sinks first: desc[u] = U over successors v of ({v} | desc[v])
            for u in reversed(order):
                s: Set[str] = set()
                for v in self._succ[u]:
                    s.add(v)
                    s |= desc[v]
                desc[u] = s
        else:
            # cyclic fallback: BFS per node
            for u in self._succ:
                seen: Set[str] = set()
                dq = deque(self._succ[u])
                while dq:
                    x = dq.popleft()
                    if x in seen:
                        continue
                    seen.add(x)
                    dq.extend(self._succ[x])
                desc[u] = seen
        self._desc = desc
        return desc

    def compute_reachability(self) -> Dict[str, Set[str]]:
        return self._descendants()

    def reaches(self, src_id: str, dst_id: str) -> bool:
        return dst_id in self._descendants()[src_id]

    # ---- transitive reduction -------------------------------------------

    def reduce_redundant_edges(self) -> None:
        """Drop edge u->v when v is reachable from another successor of u.

        Equivalent to the matrix ``Tr = T & ~(T.D)``: descendants are taken on
        the pre-reduction graph, then redundant direct edges are removed.
        """
        desc = self._descendants()
        new_succ: Dict[str, Set[str]] = {}
        for u, succ_u in self._succ.items():
            keep: Set[str] = set()
            for v in succ_u:
                redundant = any(v in desc[w] for w in succ_u if w != v)
                if not redundant:
                    keep.add(v)
            new_succ[u] = keep
        self._succ = new_succ
        self._pred = {nid: set() for nid in self._succ}
        for u, vs in self._succ.items():
            for v in vs:
                self._pred[v].add(u)
        self._invalidate()

    # ---- longest WCET path, topological DP ------------------------------

    def longest_path_wcet(self) -> float:
        order = self._topo_order()
        if order is None:
            return float("inf")
        v = {nid: 0.0 for nid in self._succ}
        for u in reversed(order):
            best = 0.0
            for w in self._succ[u]:
                cand = v[w] + self.node(w).wcet
                if cand > best:
                    best = cand
            v[u] = best
        return max((v[nid] + self.node(nid).wcet for nid in self._succ),
                   default=0.0)

    # ---- timing attributes, single topo fwd/bwd pass --------------------

    def compute_timing(self) -> None:
        order = self._topo_order()
        if order is None:
            raise ValueError("cannot compute timing on a cyclic graph")
        # forward: EST clamped by release offset; predecessors precede u in topo
        for u in order:
            nd = self.node(u)
            est = nd.offset
            for p in self._pred[u]:
                pn = self.node(p)
                if pn.est + pn.bcet > est:
                    est = pn.est + pn.bcet
            nd.est = est
            nd.eft = est + nd.bcet
        # backward: LFT clamped by absolute deadline; successors come after u
        for u in reversed(order):
            nd = self.node(u)
            lft = nd.abs_deadline
            for s in self._succ[u]:
                sn = self.node(s)
                if sn.lft - sn.wcet < lft:
                    lft = sn.lft - sn.wcet
            nd.lft = lft
            nd.lst = lft - nd.wcet


__all__ = ["GraphDAG"]
