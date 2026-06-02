# RTAS'20 single-rate-DAG reproduction & matrix-vs-graph study — overview

This document summarises the work in `multirate_dag/`, `multirate_dag_graph/`,
and `cpp_benchmark/`: a faithful reproduction of the RTAS'20 single-rate-DAG
method, a graph-algorithm reimplementation, and a head-to-head comparison
against the original authors' C++ tool. It is an index + findings log; each
package has its own README with the details.

> Scope note: this is all the *single-platform, no-networking* line of work
> (the paper that inspired `src/`). It shares no code with `src/` (the
> distributed TSN co-scheduling simulator) or with `tsn_e2e_demo/`.

## Papers reproduced / used

1. **Verucchi, Theile, Caccamo, Bertogna — "Latency-Aware Generation of
   Single-Rate DAGs from Multi-Rate Task Sets", IEEE RTAS 2020.**
   DOI 10.1109/RTAS48715.2020.00023. Original C++ tool (GPLv2):
   https://github.com/mive93/multi-rate-DAG
   *This is the method we reproduce.* Converts a multi-rate task set (+ data
   edges + latency bounds) into a single-rate DAG that optimises schedulability
   and end-to-end latency (data age, reaction time), by enumerating job
   arrangements and picking the best candidate.
2. **Kramer, Ziegenbein, Hamann (BOSCH) — "Real World Automotive Benchmarks For
   Free", WATERS 2015.** Provides IP-free statistical characteristics of a real
   engine-control ECU (period distribution, ACET/BCET/WCET factors, cause-effect
   chain structure). *We use it to generate realistic task sets.* The relevant
   tables (III periods, IV ACET, V exec-time factors, VI chain activation
   patterns, VII runnables per pattern) are encoded in
   [`multirate_dag_graph/waters.py`](multirate_dag_graph/waters.py).

PDFs: drop them under `docs/papers/` if you want them in-tree (see
[`docs/papers/README.md`](docs/papers/README.md)); they are not committed here.

## What was built

| package | what it is |
|---|---|
| [`multirate_dag/`](multirate_dag/README.md) | The **matrix** reproduction (boolean / max-plus adjacency matrices, paper Sec. IV–VI). Validated cell-for-cell against the paper's Example 1. |
| [`multirate_dag_graph/`](multirate_dag_graph/README.md) | A **graph-algorithm** backend (`GraphDAG`: Kahn topo-sort, topo DP, reverse-topo reachability) that is duck-type compatible with the matrix `SingleRateDAG`, so the *same* pipeline runs on either. Plus the WATERS generators. |
| [`cpp_benchmark/`](cpp_benchmark/README.md) | Clones the upstream **C++** tool + Eigen (git-ignored), compiles it, and times matrix-C++ vs Python-matrix vs Python-graph on identical inputs. |

Backend selection is via a `dag_factory` parameter:
`generate_dags(..., dag_factory=GraphDAG)` / `synthesize(..., dag_factory=GraphDAG)`
(defaults to the matrix `SingleRateDAG`). A `psi0=True` switch restricts the
candidate space to the upstream tool's no-parallelism arrangements (q+1 per edge)
for like-for-like comparison.

## Validation (paper Example 1)

`T0=(7,5,10,10), T1=(13,10,30,30), T2=(10,8,30,30)`, chain `{T0,T1,T2}`, max age < 50:
adjacency `T` (Fig. 3c), transitive reduction `Tr` (Fig. 3d), Table I timing,
longest WCET path = HP = 30, **data age = 30, reaction = 50**, schedulable on
2 cores, `10×3 = 30` candidates — all reproduced exactly. Full suite: **47 tests
pass** (`python -m pytest tests/ -v`).

## Complexity (the lens for every result below)

End-to-end "find the optimal DAG" cost = **(#candidates) × (per-candidate cost)**:
- `#candidates = ∏_edges (q+1)` (ψ=0) — **exponential in the number of data edges**, identical for both backends.
- per-candidate cost on an `n`-node DAG: **matrix `O(n³)`**, **graph `O(V+E)≈O(n)`**.

So `matrix_time / graph_time ≈ n² × (c_matrix / c_graph)`, where the second
factor is the **language** constant (compiled C++ vs interpreted Python, ≈ 1/100–1/200).
- **Small `n`** ⇒ the `n²` algorithm factor is tiny, the language constant
  dominates ⇒ the C++ matrix wins (it's a *language* win, not an algorithm win).
- **Large `n`** ⇒ `n²` dominates ⇒ the graph backend wins, even in Python vs C++.

## Key results

### 1. Per-DAG analysis ops, scaled by node count (`compare.py`)

Fixed period set `[5,10,20]`, size grows by **adding tasks**. The 4 matrix-heavy
ops (cycle / reach=closure / longest / reduce); cross-checked identical results.
`reach` (transitive closure), C++ matrix vs Python graph:

| tasks | nodes | C++ matrix | Python matrix | Python graph | C++ ÷ graph |
|---:|---:|---:|---:|---:|---:|
| 25 | 44 | 0.17 ms | 2.73 ms | 0.044 ms | **3.9×** |
| 120 | 203 | 24.4 ms | 75.1 ms | 0.24 ms | **102×** |
| 500 | 800 | 1792 ms | (skip) | 1.59 ms | **1125×** |

The Python **graph** backend beats even the optimised **C++ matrix** from
n ≈ 180 upward, widening with size. (Corrects an earlier hand-wave of mine that
the matrix-vs-graph gap was "mostly a Python penalty C++ would erase" — C++
closes only ~8–40× of it; the asymptotic `O(V+E)` vs `O(n³)` advantage wins.)

### 2. End-to-end synthesize, scaled by tasks (`synth_compare.py`)

Same candidate space (ψ=0), fixed periods, total-util capped so schedulable:

| config | tasks | nodes | candidates | matrix C++ | graph Py | graph speedup |
|---|---:|---:|---:|---:|---:|---:|
| t20 | 20 | ~30 | 5 | 4.0 ms | 6.6 ms | 0.60× (C++ wins) |
| t120 | 120 | ~195 | 3 | 249 ms | 64 ms | 3.9× |
| t300 | 300 | ~480 | 3 | 7590 ms | 392 ms | **19.4×** |

Crossover ~tens of nodes: tiny DAGs ⇒ C++ wins (language), big DAGs ⇒ graph wins.

### 3. Do the two latency algorithms agree? (`latcheck.py`) — YES

On the **same** candidate DAGs, the upstream `getLatencyInfo` (data age,
reaction) equals our `find_reactions` **bit-for-bit**. An earlier mismatch was a
bug in *our* harness (we copied the "doubled start" chain `{A,A,B}` from their
`main.cpp::taskset3`, which inflates values by ~one period); passing the plain
chain `{A,B}` makes them identical. So both the structural ops *and* the latency
algorithm are verified identical between backends.

### 4. Benchmark-faithful task/job configs (`bench_waters.py`)

Pure task/job (same-period runnables collapsed into one task, WCET summed):

| config | tasks | data edges | nodes | candidates | matrix C++ | graph Py | speedup |
|---|---:|---:|---:|---:|---:|---:|---:|
| verucchi (5 tasks, 15 chains) | 5 | 7 | 15 | 10125 | 257 ms | 3831 ms | 0.07× (matrix wins ~15×) |
| waters-tasklevel (Table VI/VII) | 19 | 4 | 50 | 81 | 236 ms | 191 ms | 1.24× |

The paper's evaluation size (few tasks, many chains) is **candidate-bound with
tiny DAGs** ⇒ matrix (C++) wins. The graph advantage needs big DAGs.

### 5. Scaling tasks/edges/chains, every task connected (`bench_scaling.py`)

A connected path (every task has a data edge, no isolated tasks). With a **fixed
small period set (HP=20)** the DAGs stay tiny (8–17 nodes) even as tasks/edges
grow, so the candidate count explodes (3^(tasks-1)) but matrix (C++) wins ~3×
throughout — again a *language* effect on tiny DAGs.

With a **large-HP geometric ladder** (periods 10,20,40,…) the per-DAG node count
grows ~2^tasks, and this is the regime that confirms the complexity argument: the
graph backend's `O(V+E)` per candidate overtakes the matrix `O(n³)`, and the gap
**widens with node count** (ψ=0, 4 cores, 3 chains):

| tasks | data edges | nodes | candidates | C++ matrix | Py matrix | Py graph | Pymat ÷ graph (algorithm) | C++ ÷ graph (mixed) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 | 4 | 31 | 81 | 889 ms | 831 ms | 255 ms | **3.3×** | **3.5×** |
| 6 | 5 | 63 | 243 | 17.2 s | (skip) | 1.49 s | — | **11.6×** |
| 7 | 6 | 127 | 729 | **560 s** | (skip) | 17.9 s | — | **31.4×** |

The Python graph backend beats the optimised C++ matrix tool **even end-to-end**
once the DAGs are non-trivial (already 3.5× at n=31), and the advantage grows to
31× at n=127 — exactly the `matrix/graph ≈ n² × language-const` prediction:
n more than doubling each row makes the `n²` algorithm factor swamp the language
constant. (At n=127 the C++ matrix tool spends ~9.3 **minutes** on what the graph
does in 18 s.) Raw numbers in `results_scaling.csv`.

### 6. Do both backends pick the SAME best DAG? (`struct_check.py`) — YES

Same time is one thing; same *answer* is another. For the three large-HP ladder
cases, each backend selects its best DAG **by data age alone** (`--age-only` in
C++, sum-of-chain age in Python — data age being the quantity already shown
bit-for-bit identical), and we compare the chosen DAG's **cross-task transitive
closure** (reachability over the arrangement edges + the per-task replication
chain, dummy-free). Closure equality ⟺ equal transitive reduction ⟺ equal
latency/schedulability ⟺ the same DAG. (Raw edge *sets* are NOT directly
comparable: the upstream `translateToEdges` emits a minimal arrangement and leans
on the replication chain for transitivity, while our generator emits the full
bipartite connection — same precedence, different representation.)

| tasks | nodes | candidates | C++ best age | Py best age | cross-task reachable pairs (C++/Py) | same DAG? | C++ choice ∈ Py age-optimal set? | #arrangements tied at min age |
|---:|---:|---:|---:|---:|:---:|:---:|:---:|---:|
| 5 | 31 | 81 | 30.000 | 30.000 | **176 / 176** | ✅ YES | YES | 3 |
| 6 | 63 | 243 | 29.924 | 29.924 | **780 / 780** | ✅ YES | YES | 1 |
| 7 | 127 | 729 | 29.965 | 29.965 | **2428 / 2428** | ✅ YES | YES | 27 |

Every reachable pair matches; the selected DAGs are structurally identical. The
strongest case is n=127, where **27** distinct arrangements tie at the minimum
data age yet C++ still lands on the exact same one Python does. This also explains
the only end-to-end discrepancy we saw: in the timing run the C++ best *reaction*
ran ~one period higher than Python's — **not** because a different DAG was chosen
(it wasn't), but because the upstream `getLatencyInfo` uses a slightly looser
first-reaction convention. Same DAG, same data age, different reaction bookkeeping.

> Implementation note: this required a small **local patch** to the upstream tool
> (recording each surviving DAG's arrangement permutation so `synth.exe
> --dump-best` can print the chosen DAG's pre-reduction cross-task edges). The
> patch only adds a recorder + getter; it changes no algorithm. Raw data in
> `results_struct.json`.

## Two deliberate simplifications in the reproduction

1. **No synchronization/dummy nodes** — the paper's σ/δ "time skeleton" is folded
   into per-job `[offset, deadline]` bounds. Equivalent for all reported
   quantities (timing, cycle, age/reaction); only the intermediate `D` matrix
   differs (and `D` is never an output). See `multirate_dag/`'s README / CLAUDE.md.
2. **Non-harmonic permutations approximated** — harmonic pairs reproduced exactly
   (Example 1); non-harmonic use activation-window overlap + a homogeneous policy.

Also note the **upstream C++ enumerates fewer arrangements than its own paper**:
`MultiEdge.cpp` uses `q+1` per edge (no-parallelism, ψ=0) whereas the paper's
eq. 14 is `(q+1)(q+2)/2` (sums over parallelism ψ). Our default follows the
paper; `psi0=True` matches the code.

## How to run everything

```bash
python -m pytest tests/ -v                       # 47 tests
python -m multirate_dag.example_paper            # reproduce paper Example 1
python -m multirate_dag_graph.benchmark          # Python matrix vs graph (per-DAG sweep)
bash   cpp_benchmark/build.sh                     # clone upstream + Eigen, compile bench/synth
python cpp_benchmark/compare.py 25 60 120 250 500 # C++ matrix vs Py matrix vs Py graph (per-DAG)
python cpp_benchmark/synth_compare.py             # end-to-end find-optimal, task-scaled
python cpp_benchmark/latcheck.py                  # latency-algorithm cross-check
python cpp_benchmark/bench_waters.py              # verucchi + WATERS task/job configs
python cpp_benchmark/bench_scaling.py             # scale tasks/edges/chains (large-HP ladder)
python cpp_benchmark/struct_check.py              # confirm both backends pick the SAME best DAG
```

Raw benchmark data is saved as `cpp_benchmark/results_*.{csv,json}` so tables can
be regenerated without re-running.
