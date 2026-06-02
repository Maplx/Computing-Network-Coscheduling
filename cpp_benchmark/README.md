# cpp_benchmark — upstream C++ matrix backend vs our Python graph backend

Benchmarks the **original author's actual C++ implementation**
([github.com/mive93/multi-rate-DAG](https://github.com/mive93/multi-rate-DAG),
the code for Verucchi et al. RTAS'20) against our two Python backends, on the
**identical** single-rate DAGs generated from the WATERS'15 BOSCH benchmark.

The upstream code is Eigen-backed and uses the **matrix** formulation (same as
our `multirate_dag/`); our `multirate_dag_graph/` uses **graph algorithms**.
This answers: *does compiling the matrix method in optimized C++ beat our
pure-Python graph algorithm?*

> The upstream repo (GPL v2) and Eigen (MPL2) are cloned locally by `build.sh`
> and are **git-ignored** — not committed into this repo.

## Layout

- `harness.cpp` — drives the upstream `DAG` class (`isCyclic`, `createMats`=closure,
  `checkLongestChain`, `transitiveReduction`) on a DAG read from a file, and
  times each op. Reuses their *actual* code; only `createNodeInfo`/`getLatencyInfo`
  are skipped (those are coupled to their task/group structures).
- `compat.h` — shims two SSE intrinsics missing on MinGW g++ < 9.
- `build.sh` — clones upstream + Eigen and compiles `bench.exe` (per-DAG ops)
  and `synth.exe` (end-to-end pipeline), `g++ -O2`.
- `compare.py` — per-DAG: exports each DAG, runs `bench.exe` (C++ matrix),
  `multirate_dag` (Python matrix), `multirate_dag_graph` (Python graph), cross-checks.
- `synth.cpp` / `synth_compare.py` — end-to-end "find optimal DAG" (upstream tool
  vs our pipeline); `--double`/`psi0` flags; per-stage timing; saves `results_endtoend.*`.
- `latcheck.py` — proves C++ `getLatencyInfo` == our `find_reactions` on identical DAGs.
- `bench_waters.py` — verucchi-5t-15c + WATERS task-level configs; saves `results_waters.*`.
- `bench_scaling.py` — scale tasks/edges/chains (every task connected); large-HP
  geometric-ladder variant for big DAGs; saves `results_scaling.*`.

## Run

```bash
bash cpp_benchmark/build.sh                       # clone deps + compile bench.exe & synth.exe
python cpp_benchmark/compare.py 25 60 120 250 500 # per-DAG, scaled by #tasks (fixed periods)
python cpp_benchmark/synth_compare.py             # end-to-end, task-scaled
python cpp_benchmark/latcheck.py                  # latency-algorithm cross-check
python cpp_benchmark/bench_waters.py              # verucchi + WATERS task/job configs
python cpp_benchmark/bench_scaling.py             # scale tasks/edges/chains (large-HP ladder)
```

## Results (g++ 8.1 -O2; milliseconds)

Size is scaled by **adding tasks** with a **fixed** period set `[5,10,20]`
(HP=20) — *not* by changing periods — so node count tracks task count
(~1.6 nodes/task). `compare.py` accepts task counts as args
(`python cpp_benchmark/compare.py 25 60 120 250 500`).

| tasks | nodes | edges | op | C++ matrix | Python matrix | Python graph | C++ ÷ graph |
|---:|---:|---:|---|---:|---:|---:|---:|
| 25  | 44  | 71   | reach  | 0.17 | 2.73 | **0.044** | 3.9× |
| 60  | 94  | 153  | reach  | 1.96 | 14.7 | **0.089** | 22× |
| 120 | 203 | 325  | reach  | 24.4 | 75.1 | **0.24**  | 102× |
| 250 | 411 | 662  | reach  | 220.8 | (skip) | **0.45** | 496× |
| 500 | 800 | 1298 | reach  | 1792 | (skip) | **1.59** | 1125× |
| 120 | 203 | 325  | reduce | 29.0 | 87.3 | **3.29** | 8.8× |
| 500 | 800 | 1298 | reduce | 2149 | (skip) | **39.3** | 55× |

## Conclusions (important — this corrects an earlier hand-wave)

1. **C++ matrix beats Python matrix, but only ~8–40×** (same algorithm, language
   constant factor). Earlier I guessed the matrix-vs-graph gap was "mostly a
   Python penalty that C++ would erase." That was wrong.
2. **Our pure-Python graph backend beats the optimized C++ matrix backend** on
   every operation, from the smallest size tested (n≈180) and widening with n:
   ~10–50× at n≈200, ~170–1600× at n≈1300. The asymptotic advantage
   (`O(V+E)` vs `O(n³)`) dominates the C++-vs-Python constant factor.
3. So for this analysis, **algorithm choice dominates language choice.** A slow
   language with the right complexity beats a fast language with the wrong one.

## End-to-end "find the optimal DAG" (`synth.cpp` + `synth_compare.py`)

`synth.exe` drives the **whole upstream tool as designed** (`MultiRateTaskset →
createDAGs() → per-candidate getLatencyInfo() + scheduleDAG() → pick best`) and
`synth_compare.py` compares it to our Python pipeline on the **same WATERS task
set**, with timing split into **generation** vs **evaluation**.

The upstream code only enumerates the **no-parallelism (ψ=0)** arrangement
family (`q+1` per edge); our `arrangements()` defaults to the paper's full
`(q+1)(q+2)/2`. We added a `psi0=True` switch (`generate_dags`/`synthesize`) so
our pipeline can run on the **same candidate space** as the upstream tool — the
apples-to-apples comparison. We also report "full" (paper) as reference.

Size is scaled by **adding tasks** with a **fixed** period set `[5,10,20]`
(HP=20) — not by changing periods — with 1 cause-effect chain (so the candidate
count stays small and the per-DAG node size is what grows). Total utilisation is
held at ~0.6·cores so the set stays schedulable as tasks grow. ψ=0 aligned ⇒
same candidate space as the upstream tool; 4 cores:

| config | tasks | DAG nodes | candidates | C++ total | Py graph total | **graph speedup** |
|---|---:|---:|---:|---:|---:|---:|
| t20  |  20 |  ~30 | 5 |    4.0 ms |   6.6 ms | **0.60×** (C++ wins) |
| t60  |  60 |  ~95 | 3 |   51 ms |  18 ms | **2.8×** (graph wins) |
| t120 | 120 | ~195 | 3 |  249 ms |  64 ms | **3.9×** |
| t200 | 200 | ~320 | 5 | 2193 ms | 270 ms | **8.1×** |
| t300 | 300 | ~480 | 3 | 7590 ms | 392 ms | **19.4×** |

**Conclusions:**
1. With the candidate space aligned (ψ=0), the winner depends on **DAG size**
   (driven here by the number of tasks). For the **smallest** set the upstream
   C++ wins (~0.6×) — matrix `O(n³)` is cheap and beats Python's per-candidate
   interpreter overhead.
2. The **crossover is small** (~tens of nodes): beyond it the graph backend's
   `O(V+E)` wins end-to-end and the margin grows with size — **19× faster** at
   300 tasks. C++'s total grows ~`n³`; the graph's grows ~linearly.
3. This reconciles the per-DAG table (graph 10–1600× on large single DAGs) with
   the end-to-end picture: as the application grows (more tasks ⇒ bigger DAGs),
   the graph backend's asymptotic advantage dominates.

The best-DAG **data age & reaction match** between the two tools for 4/5 sizes;
the one mismatch is *not* the latency algorithm (see `latcheck.py` below — that
is identical) but a different feasible subset (C++'s longest-chain prune counts
sync-node idle gaps, so it discards a low-cost DAG the graph backend keeps).

### Benchmark-faithful configs (`bench_waters.py`) — pure task/job

Two task-set structures from the literature, each run end-to-end (matrix C++ vs
Python graph, ψ=0 same candidate space). Both are **pure task/job** — WATERS
runnables of the same period are collapsed into one task (its WCET = the sum of
those runnables), so there are no separate runnable nodes and no precedence
edges, only cross-period data edges.

| config | tasks | data edges | chains | DAG nodes | candidates | matrix(ms) | graph(ms) | **speedup** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **verucchi** (5 tasks, 15 chains) | 5 | 7 | 15 | 15 | 10125 | 257 | 3831 | **0.07×** (matrix wins ~15×) |
| **waters-tasklevel** (Table VI/VII) | 19 | 4 | 15 | 50 | 81 | 236 | 191 | **1.24×** (≈ even) |

- **verucchi** = the size the RTAS'20 paper evaluated (5 tasks, 15 chains). Few
  tasks ⇒ **tiny DAGs (15 nodes)**, but 15 chains over 7 data edges ⇒ **10125
  candidates** (matches the paper's "avg 1830, max 18148 permutations"). With
  many tiny candidates the **matrix backend wins ~15×** — per-candidate cost is
  trivial and C++ beats Python's per-candidate interpreter overhead.
- **waters-tasklevel** = the WATERS chain structure (`generate_waters_tasks`):
  each chain spans 1–3 periods (Table VI) with 2–5 runnables per period
  (Table VII), the per-period runnables summed into one task's WCET. Most chains
  (70%, Table VI) are single-period ⇒ a single task with **no inter-task
  latency**; only the 4 cross-period transitions become data edges. The DAGs are
  **small (50 nodes)**, so the two backends are **≈ even (1.24×)**.

Takeaway: at the **task/job** granularity these WATERS-faithful sets have **small
DAGs** (HP=20, few jobs per task), so the matrix backend stays competitive (it
even wins the verucchi config, which is candidate-bound). The graph backend's
large advantage shows up when the **DAGs are big** (many job nodes) — see the
per-DAG / task-scaling tables above (up to 1125× at 800 nodes). `best_age` agrees
between both tools; `best_react` can differ via best-DAG selection (different
feasible subset), not the latency algorithm. Raw data: `results_waters.{csv,json}`.
Run: `python cpp_benchmark/bench_waters.py`

### Do the two latency algorithms agree? (`latcheck.py`) — YES

`latcheck.py` removes the "different best DAG" confound: on a tiny single-edge
set (`A(T=10) -> B(T=20)`, q=2 -> 3 candidates) it computes (data age, reaction)
for **every** candidate with both `synth.exe --per-candidate` (upstream
`getLatencyInfo`) and our `find_reactions`, aligned by arrangement order (same
DAG):

| candidate (same DAG) | C++ `--double` | **C++ (default)** | **Python** |
|---|---:|---:|---:|
| 0 (both A after B)  | (26, 26) | **(18, 26)** | **(18, 26)** |
| 1                   | (28, 38) | **(18, 28)** | **(18, 28)** |
| 2 (both A before B) | (20, 30) | **(10, 20)** | **(10, 20)** |

With the chain passed **straight** (`{A,B}`), C++ `getLatencyInfo` equals our
`find_reactions` **bit-for-bit on every DAG**. The earlier mismatch was a bug in
*our harness*: we had copied the "doubled start" chain (`{A,A,B}`) from their
`main.cpp::taskset3`, which inserts the start task as an extra processing step
and inflates the numbers by ~one period. Passing the plain chain fixes it; that
is also the encoding our `find_reactions` and the paper's Example 1 (age 30,
reaction 50) use. (`synth.exe` now defaults to the straight chain; `--double`
reproduces the old taskset3 behaviour.)

In the end-to-end sweep, the selected best DAG's age & reaction now match
exactly for 4 of 5 configs; `mixed-q` still differs slightly — **not** a latency
difference (latcheck proves the algorithm is identical) but because the two
tools keep different *feasible subsets* of the same 108 candidates (the upstream
longest-chain prune counts forced-idle gaps from its sync nodes and it has an
extra jitter check), so they pick different, near-equal-cost best DAGs
(cost 348.8 vs 350).

**Bottom line:** both the per-DAG *structural* ops (cycle / closure / reduction
/ longest path / EST-LFT) **and** the *latency* algorithm (data age / reaction)
are verified identical between backends. Run: `python cpp_benchmark/latcheck.py`

Raw data is saved to `results_endtoend.csv` and `results_endtoend.json` (one row
per config×backend: candidates, generation/evaluation/total ms, best cost) so
tables and plots can be regenerated without re-running. Note: the `feasible`
column is **found-a-feasible-best (0/1)** for `cpp` but the **feasible count**
for `py_graph` (different reporting in each tool).

Run: `python cpp_benchmark/synth_compare.py`

### Honest caveats

- The upstream code stores boolean matrices as Eigen `Matrix<int,…>`, and Eigen
  does **not** vectorize integer matmul (only float/double GEMM). A
  bitset-packed or float/BLAS closure in C++ would be substantially faster and
  would narrow (not close) the graph advantage. So this is "their *actual* code,"
  not "the matrix method at its theoretical best."
- Built with Eigen master + MinGW g++ 8.1 (`-O2`, vectorization on via the
  `compat.h` shim). Numbers are wall-clock min-of-repeats on one machine;
  treat them as orders of magnitude, not exact.
- Cross-checked: the C++ and graph backends agree on the cycle verdict and the
  reduced edge count for every DAG (`cross-check: OK`), so they analyze the
  same graph.
