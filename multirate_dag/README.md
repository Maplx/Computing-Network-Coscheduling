# multirate_dag — reproduction of Verucchi et al. (RTAS 2020)

A self-contained Python reproduction of:

> M. Verucchi, M. Theile, M. Caccamo, M. Bertogna,
> **"Latency-Aware Generation of Single-Rate DAGs from Multi-Rate Task Sets"**,
> IEEE RTAS 2020. DOI 10.1109/RTAS48715.2020.00023.
> Original C++ tool: https://github.com/mive93/multi-rate-DAG

The paper converts a **multi-rate periodic task set** (with data edges and
latency constraints) into a **single-rate DAG** that is schedulable on a
single homogeneous multi-core platform and that minimizes end-to-end latency
(data age + reaction time) of the given task chains.

> **Scope.** This is a *single-platform, no-networking* model — exactly the
> setting of the paper. It is intentionally **separate from `src/`** (the
> distributed TSN co-scheduling simulator) and shares no code with it.

## Why this package exists

`src/` (Simulator A) was inspired by this paper but adds a network layer and
drops the paper's DAG-candidate generation/optimization. This package
reproduces the *original* method so the two can be compared side by side.

| | This paper (`multirate_dag/`) | `src/` (Simulator A) |
|---|---|---|
| Platform | one multi-core platform, `p` global processors | distributed ECUs/CUs + TSN network |
| Network | none (shared memory, cost in WCET) | streams/frames/MTU/links/routing |
| Scheduling | global non-preemptive list scheduling, deadline = LFT | per-CU non-preemptive data-aware EDF |
| Method | generate **many** candidate DAGs, pick best | one deterministic pipeline, one design point |
| Job dependency | enumerate all job **arrangements**, optimize latency | "latest-previous-producer" heuristic |
| Latency | formal **data age + reaction time** (EST/LST/EFT/LFT) | job-chain reconstruction only |
| Math | boolean adjacency matrices, transitive closure/reduction | plain dataclasses + event-driven sim |

## Module map (paper section → file)

| File | Paper | Contents |
|---|---|---|
| `models.py` | III | `MultiRateTask`, `DataEdge`, `PrecedenceEdge`, `TaskChain`, `Node`, `hyperperiod` |
| `boolean_matrix.py` | IV | boolean product, `max_product`, transitive closure (eq. 6), transitive reduction (eq. 18), cycle test (eq. 7), longest-path values (eq. 9-10) |
| `dag.py` | III-B, VI | `SingleRateDAG`: adjacency `T`, EST/LST/EFT/LFT, longest-path & cycle checks |
| `generation.py` | V | 4-stage generation: replication, synchronization (folded into per-job [offset, deadline] bounds), permutation **arrangements**, transitive reduction |
| `latency.py` | VI-A | `find_reactions` (Algorithm 1), `data_age`, `reaction_time` |
| `schedulability.py` | VI-B | `schedule_dag` (Algorithm 2) + static schedule extraction |
| `pipeline.py` | V-VII | `synthesize`: generate → prune → filter by constraints + schedulability → select best |
| `example_paper.py` | V Example 1 | reproduces & checks the published numbers |

### Two deliberate simplifications

1. **Synchronization nodes are folded into bounds.** The paper inserts σ/δ
   (sync/dummy) nodes purely to pin each job into its `[offset, offset + D]`
   window. We carry that window on the job (`Node.offset` / `abs_deadline`) and
   enforce it in `compute_timing`. This yields the *same* timing attributes and
   matches the paper's "simplified, without synchronization and dummy nodes"
   printed matrices (footnote 2), with smaller matrices.
2. **Non-harmonic permutations are approximated.** Harmonic period pairs
   (`Ts % Tf == 0`, e.g. Example 1) are reproduced exactly. For non-harmonic
   pairs, each slow job's interacting fast jobs are found by activation-window
   overlap (eqs. 11-12) and the extra (`q+1`) job is absorbed into the parallel
   bucket — a deterministic homogeneous policy, not the paper's full
   non-harmonic enumeration.

## Run

```bash
# from the repo root
python -m multirate_dag.example_paper      # reproduce Example 1 + self-check
python -m pytest tests/test_multirate_dag.py -v
```

## Verified against the paper (Example 1)

Task set `T0=(7,5,10,10)`, `T1=(13,10,30,30)`, `T2=(10,8,30,30)`,
chain `{T0,T1,T2}`, max data age `< 50`:

- adjacency matrix `T` (Fig. 3c) and transitive reduction `Tr` (Fig. 3d) ✓
- EST/LST/EFT/LFT per job (Table I) ✓
- longest WCET path `= 30 = HP` ✓
- **data age = 30, reaction time = 50** ✓
- schedulable on 2 processors (Fig. 7) ✓
- generation produces `10 × 3 = 30` candidate DAGs; pruning + selection picks a
  DAG achieving data age 30 ✓

## Quick start

```python
from multirate_dag import MultiRateTask, DataEdge, TaskChain, synthesize

tasks = [
    MultiRateTask("T0", wcet=7, bcet=5, period=10, deadline=10),
    MultiRateTask("T1", wcet=13, bcet=10, period=30, deadline=30),
    MultiRateTask("T2", wcet=10, bcet=8, period=30, deadline=30),
]
edges = [DataEdge("T0", "T1"), DataEdge("T1", "T2")]
chain = TaskChain("T0->T1->T2", ("T0", "T1", "T2"), max_age=50)

res = synthesize(tasks, edges, [chain], num_processors=2)
print(res.num_generated, res.num_feasible, res.best_latencies)
```
