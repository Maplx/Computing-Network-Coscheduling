# multirate_dag_graph — graph-algorithm backend + WATERS benchmark

Reproduces the same single-rate-DAG analysis as [`multirate_dag/`](../multirate_dag)
(Verucchi et al., RTAS 2020), but replaces the **boolean / max-plus matrix**
operations with **classic graph algorithms** at minimal complexity, and
benchmarks the two backends on realistic task sets generated from the
**WATERS'15 BOSCH automotive benchmark** (Kramer, Ziegenbein, Hamann).

> In scope, self-contained, no networking. Does not touch `tsn_e2e_demo/`.

## Why

`multirate_dag/` formulates every DAG operation as a matrix product (uniform,
all-pairs, vectorizable — but `O(n³)`-class in pure Python). For a single run
each of these has a textbook graph algorithm that is equal or better in big-O.
This package implements those and measures the actual difference.

| operation | matrix (`multirate_dag`) | graph (this package) |
|---|---|---|
| cycle detection | `(T∨I)ⁿ` state propagation, ~`O(n³)` | Kahn topological sort, `O(V+E)` |
| reachability | `(T∨I)ⁿ & ¬I`, `O(n³ log n)` | reverse-topo descendant union, `O(V·E)` |
| transitive reduction | `T & ¬(T·D)`, `O(n³)` | per-node descendant test, `O(V·E)` |
| longest WCET path | maxProduct fixed point, `O(n³)` | topological DP, `O(V+E)` |
| EST/LST/EFT/LFT | fixed-point iteration | one topo forward + one backward pass, `O(V+E)` |

`GraphDAG` is **duck-type compatible** with `multirate_dag.dag.SingleRateDAG`,
so the *identical* pipeline runs on either backend:

```python
from multirate_dag.pipeline import synthesize
from multirate_dag_graph import GraphDAG
res = synthesize(tasks, edges, chains, num_processors=2, dag_factory=GraphDAG)
```

## Files

- `graph_dag.py` — `GraphDAG`: adjacency-list DAG with the graph algorithms above.
- `waters.py` — WATERS'15 generator (`generate_taskset`) using the paper's
  period distribution (Table III), ACET ranges (Table IV), BCET/WCET factors
  (Table V), and cause-effect-chain structure (Tables VI/VII); plus
  `build_single_dag` (one representative single-rate DAG via replication +
  latest-producer wiring, so analysis can be timed on large DAGs without the
  exponential candidate enumeration).
- `benchmark.py` — times each operation on both backends, cross-checks the
  results are identical, and sweeps DAG size.

## Run

```bash
# from the repo root
python -m multirate_dag_graph.benchmark                 # default size sweep
python -m multirate_dag_graph.benchmark 150 300 600     # custom node targets
python -m pytest tests/test_multirate_dag_graph.py -v   # equivalence tests
```

`period_pool` fixes `HP = lcm(pool)`; node count = `Σ HP/period` over tasks, so
the benchmark sweeps size by adding tasks. The matrix backend is skipped above
`MATRIX_NODE_CAP` nodes (pure-Python `O(n³)` becomes impractical).

## Measured result (pure-Python, pool `[10,20,50,100,1000]`, HP = 1000)

| nodes | edges | matrix total | graph total | speedup |
|---:|---:|---:|---:|---:|
| 211 | 218 | 716 ms | 2.6 ms | **273×** |
| 441 | 461 | 5 235 ms | 12.1 ms | **433×** |
| 701 | 787 | *(skipped)* | 28 ms | — |
| 1283 | 1339 | *(skipped)* | 44 ms | — |

Per operation at n=441: `reach` **1657×**, `longest` **1252×**, `cycle`
**969×**, `reduce` **493×**. The two ops that are *not* matrix-multiplies in
`multirate_dag` — `timing` (fixed-point iteration) and `latency` (reaction walk
on prebuilt reachability) — show only ~1–12×, as expected. **Every cross-check
reports identical results**, confirming `GraphDAG` is a faithful drop-in.

Takeaways:
1. The matrix formulation's cost is real here — it scales `~O(n³)` and becomes
   impractical past a few hundred job nodes in pure Python, while the graph
   backend stays in tens of milliseconds into the thousands of nodes.
2. The gap is an **implementation/constant-factor** story, not a correctness
   one: results are bit-for-bit identical. The matrix version would close much
   of the gap if backed by bitsets/NumPy/BLAS; the graph version gets the
   minimal-complexity win directly.
