"""Boolean / max-plus matrix algebra used by the DAG analysis (paper Sec. IV).

A DAG over n nodes is represented as an adjacency matrix ``T`` with the
**row = source** convention used throughout this reproduction:

    T[i][j] == 1  iff  there is an edge  i -> j.

(The paper's text adopts the transpose "column-row" convention so that state
vectors are left-multiplied; the *printed* matrices in the paper read row =
source, which is what we match here. Reachability results are identical up to
transpose.)

Provided operations:
  - bool_product            : Boolean matrix product (eq. 1-2)
  - max_product             : max-product of a Boolean and a real matrix (eq. 3-4)
  - transitive_closure      : D = (T | I)^n & ~I            (eq. 6)
  - transitive_reduction    : Tr = T & ~(T . D)             (eq. 18)
  - has_cycle               : state propagation cycle test  (eq. 7)
  - longest_path_values     : v* = maxProduct(T, v* + c)    (eq. 9-10)
"""

from __future__ import annotations

from typing import List

Matrix = List[List[int]]
RealVec = List[float]
RealMat = List[List[float]]


# ------------------------------------------------------------
# Boolean products and closures
# ------------------------------------------------------------

def bool_product(a: Matrix, b: Matrix) -> Matrix:
    """C = A B with c[i][j] = OR_k (a[i][k] AND b[k][j])   (eq. 1-2)."""
    n = len(a)
    m = len(b)
    p = len(b[0]) if b else 0
    out = [[0] * p for _ in range(n)]
    for i in range(n):
        ai = a[i]
        oi = out[i]
        for k in range(m):
            if ai[k]:
                bk = b[k]
                for j in range(p):
                    if bk[j]:
                        oi[j] = 1
    return out


def bool_or(a: Matrix, b: Matrix) -> Matrix:
    return [[1 if (a[i][j] or b[i][j]) else 0 for j in range(len(a[0]))]
            for i in range(len(a))]


def identity(n: int) -> Matrix:
    return [[1 if i == j else 0 for j in range(n)] for i in range(n)]


def transitive_closure(t: Matrix) -> Matrix:
    """D = (T | I)^n & ~I  (eq. 6).

    D[i][j] == 1 iff there is a path i -> j of length >= 1 (j is a
    descendant of i). The self-loops added by (T | I) let a single n-th power
    capture all walks of length <= n; the diagonal is then cleared.
    """
    n = len(t)
    if n == 0:
        return []
    m = bool_or(t, identity(n))
    # repeated squaring is enough; n multiplications also work. Use squaring.
    result = m
    # (T|I)^n via exponentiation by squaring
    power = m
    exp = n
    result = identity(n)
    while exp > 0:
        if exp & 1:
            result = bool_product(result, power)
        exp >>= 1
        if exp > 0:
            power = bool_product(power, power)
    # clear diagonal (& ~I)
    for i in range(n):
        result[i][i] = 0
    return result


def transitive_reduction(t: Matrix, d: Matrix | None = None) -> Matrix:
    """Tr = T & ~(T . D)  (eq. 18).

    (T . D)[i][j] == 1 iff i can reach j in *more than one* step; removing
    those direct edges leaves the unique minimal edge set with the same
    reachability.
    """
    n = len(t)
    if n == 0:
        return []
    if d is None:
        d = transitive_closure(t)
    td = bool_product(t, d)
    return [[1 if (t[i][j] and not td[i][j]) else 0 for j in range(n)]
            for i in range(n)]


# ------------------------------------------------------------
# Cycle detection via state propagation (eq. 7)
# ------------------------------------------------------------

def has_cycle(t: Matrix) -> bool:
    """True iff the graph contains a cycle.

    Start with x0 = 1 (all nodes active) and propagate x_{k+1} = T x_k. In an
    acyclic graph every path has length < n, so after n steps the state must
    be all-zero. If any node is still active, a cycle exists.
    """
    n = len(t)
    if n == 0:
        return False
    x = [1] * n
    for _ in range(n):
        nx = [0] * n
        for j in range(n):           # source j active?
            if x[j]:
                tj = t[j]
                for i in range(n):   # j -> i
                    if tj[i]:
                        nx[i] = 1
        x = nx
        if not any(x):
            return False
    return any(x)


# ------------------------------------------------------------
# Longest-path (max-product) value propagation (eq. 9-10)
# ------------------------------------------------------------

def longest_path_values(t: Matrix, c: RealVec) -> RealVec:
    """Fixed point of  v = maxProduct(T, v + c)  (eq. 9).

    With T[i][j] = 1 iff i -> j and column-style propagation, the paper sets
    v_i = max over predecessors. We compute the equivalent: v[i] = max over
    successors j of (v[j] + c[j]); i.e. v[i] is the largest sum of successors'
    execution times on any path leaving i. ``v[i] + c[i]`` is then the longest
    path *through* i. Returns the converged v*.
    """
    n = len(t)
    v = [0.0] * n
    for _ in range(n + 1):
        nv = [0.0] * n
        changed = False
        for i in range(n):
            best = 0.0
            ti = t[i]
            for j in range(n):
                if ti[j]:
                    cand = v[j] + c[j]
                    if cand > best:
                        best = cand
            nv[i] = best
            if abs(best - v[i]) > 1e-12:
                changed = True
        v = nv
        if not changed:
            break
    return v


__all__ = [
    "Matrix", "RealVec", "RealMat",
    "bool_product", "bool_or", "identity",
    "transitive_closure", "transitive_reduction",
    "has_cycle", "longest_path_values",
]
