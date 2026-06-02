"""SingleRateDAG: the (V, E, HP) output structure plus timing analysis.

Holds the node list and the boolean adjacency matrix, and computes the four
timing attributes per node (paper Sec. VI):

    EST_i = max(offset_i,  max_{j -> i} (EST_j + BC_j))
    EFT_i = EST_i + BC_i
    LFT_i = min(absDeadline_i, min_{i -> j} (LFT_j - WC_j))
    LST_i = LFT_i - WC_i

The offset / absolute-deadline clamps fold in the role of the paper's
synchronization nodes (which exist only to pin every job into its
[offset, offset + D] window). This yields the *same* timing attributes as the
explicit sync-node construction while keeping the matrices small — exactly the
"simplified, without synchronization and dummy nodes" representation the paper
uses for its printed matrices (footnote 2).
"""

from __future__ import annotations

from typing import Dict, List, Optional

from . import boolean_matrix as bm
from .models import KIND_SINK, KIND_SOURCE, Node


class SingleRateDAG:
    """A single-rate DAG: ordered nodes + adjacency + hyper-period."""

    def __init__(self, nodes: List[Node], hp: float):
        self.nodes: List[Node] = nodes
        self.hp: float = hp
        self.index: Dict[str, int] = {n.node_id: i for i, n in enumerate(nodes)}
        n = len(nodes)
        self.T: bm.Matrix = [[0] * n for _ in range(n)]
        self._closure: Optional[bm.Matrix] = None

    # ---- structure ------------------------------------------------------

    def add_edge(self, src_id: str, dst_id: str) -> None:
        i, j = self.index[src_id], self.index[dst_id]
        self.T[i][j] = 1
        self._closure = None

    def has_edge(self, src_id: str, dst_id: str) -> bool:
        return self.T[self.index[src_id]][self.index[dst_id]] == 1

    def successors(self, node_id: str) -> List[str]:
        i = self.index[node_id]
        return [self.nodes[j].node_id for j in range(len(self.nodes)) if self.T[i][j]]

    def predecessors(self, node_id: str) -> List[str]:
        j = self.index[node_id]
        return [self.nodes[i].node_id for i in range(len(self.nodes)) if self.T[i][j]]

    # ---- matrix helpers (paper Sec. IV) ---------------------------------

    def closure(self) -> bm.Matrix:
        if self._closure is None:
            self._closure = bm.transitive_closure(self.T)
        return self._closure

    def clear_cache(self) -> None:
        """Drop the cached transitive closure (for re-timing recomputation)."""
        self._closure = None

    def reduce_redundant_edges(self) -> None:
        """Apply transitive reduction in place (4th generation stage)."""
        self.T = bm.transitive_reduction(self.T, self.closure())
        self._closure = None

    def has_cycle(self) -> bool:
        return bm.has_cycle(self.T)

    def reaches(self, src_id: str, dst_id: str) -> bool:
        """True iff there is a path src -> dst (dst is a descendant of src)."""
        d = self.closure()
        return d[self.index[src_id]][self.index[dst_id]] == 1

    def compute_reachability(self):
        """Full all-pairs reachability (the matrix transitive closure)."""
        return self.closure()

    def edges(self):
        """Set of (src_id, dst_id) for every 1 in the adjacency matrix."""
        n = len(self.nodes)
        ids = [nd.node_id for nd in self.nodes]
        return {
            (ids[i], ids[j])
            for i in range(n) for j in range(n) if self.T[i][j]
        }

    # ---- longest path / schedulability sanity (eq. 9) -------------------

    def longest_path_wcet(self) -> float:
        """Max over nodes of (v*[i] + WC_i): the heaviest WCET path.

        If this exceeds HP the DAG cannot be statically scheduled within one
        hyper-period and is discarded during generation.
        """
        c = [n.wcet for n in self.nodes]
        v = bm.longest_path_values(self.T, c)
        return max((v[i] + c[i] for i in range(len(self.nodes))), default=0.0)

    # ---- timing attributes (paper Sec. VI) ------------------------------

    def compute_timing(self) -> None:
        """Fill est/eft/lft/lst for every node via fixed-point iteration."""
        nodes = self.nodes
        n = len(nodes)
        T = self.T

        # preds[j] / succs[i] as index lists
        preds: List[List[int]] = [[] for _ in range(n)]
        succs: List[List[int]] = [[] for _ in range(n)]
        for i in range(n):
            for j in range(n):
                if T[i][j]:
                    succs[i].append(j)
                    preds[j].append(i)

        # forward: EST clamped below by the job's release offset
        est = [nd.offset for nd in nodes]
        for _ in range(n + 1):
            changed = False
            for i in range(n):
                base = nodes[i].offset
                for p in preds[i]:
                    base = max(base, est[p] + nodes[p].bcet)
                if base > est[i] + 1e-12:
                    est[i] = base
                    changed = True
            if not changed:
                break

        # backward: LFT clamped above by the job's absolute deadline
        lft = [nd.abs_deadline for nd in nodes]
        for _ in range(n + 1):
            changed = False
            for i in range(n):
                base = nodes[i].abs_deadline
                for s in succs[i]:
                    base = min(base, lft[s] - nodes[s].wcet)
                if base < lft[i] - 1e-12:
                    lft[i] = base
                    changed = True
            if not changed:
                break

        for i, nd in enumerate(nodes):
            nd.est = est[i]
            nd.eft = est[i] + nd.bcet
            nd.lft = lft[i]
            nd.lst = lft[i] - nd.wcet

    # ---- introspection --------------------------------------------------

    def job_nodes(self) -> List[Node]:
        return [n for n in self.nodes if n.is_job]

    def node(self, node_id: str) -> Node:
        return self.nodes[self.index[node_id]]

    def matrix_str(self, mat: Optional[bm.Matrix] = None) -> str:
        """Pretty 0/1 matrix with node labels, for comparing to the paper."""
        mat = self.T if mat is None else mat
        labels = [n.label for n in self.nodes]
        w = max(len(l) for l in labels)
        head = " " * (w + 2) + " ".join(f"{l:>{max(1, len(l))}}" for l in labels)
        rows = [head]
        for i, lab in enumerate(labels):
            cells = " ".join(str(mat[i][j]) for j in range(len(labels)))
            rows.append(f"{lab:>{w}}  {cells}")
        return "\n".join(rows)


__all__ = ["SingleRateDAG"]
