# Reference papers

The two papers behind `multirate_dag/`, `multirate_dag_graph/`, and
`cpp_benchmark/`. The PDFs themselves are **not committed** (size / licensing);
drop them in this folder if you want them in-tree, with these names:

- `Verucchi_RTAS2020_single_rate_DAGs.pdf`
- `Kramer_WATERS2015_automotive_benchmarks.pdf`

## 1. The method we reproduce

> M. Verucchi, M. Theile, M. Caccamo, M. Bertogna,
> **"Latency-Aware Generation of Single-Rate DAGs from Multi-Rate Task Sets"**,
> 2020 IEEE Real-Time and Embedded Technology and Applications Symposium (RTAS),
> pp. 226–238. DOI: 10.1109/RTAS48715.2020.00023.

Original C++ implementation (GPLv2): https://github.com/mive93/multi-rate-DAG
(cloned locally by `cpp_benchmark/build.sh`, git-ignored).

Core ideas reproduced: 4-stage DAG generation (replication → synchronization →
permutation/arrangements → transitive reduction); boolean/max-plus matrix
analysis (closure, reduction, cycle test, longest path); EST/LST/EFT/LFT timing;
data-age & reaction-time via `findReactions` (Algorithm 1); list-scheduling
schedulability (Algorithm 2); best-DAG selection by weighted latency.

## 2. The benchmark we generate task sets from

> S. Kramer, D. Ziegenbein, A. Hamann (Robert Bosch GmbH),
> **"Real World Automotive Benchmarks For Free"**,
> 6th Int. Workshop on Analysis Tools and Methodologies for Embedded and
> Real-time Systems (WATERS), 2015.

The IP-free characteristics we use are encoded in
[`multirate_dag_graph/waters.py`](../../multirate_dag_graph/waters.py):

- **Table III** — runnable/task distribution among periods (1/2/5/10/20/50/100/200/1000 ms) → `PERIOD_SHARE`.
- **Table IV** — per-period average execution time (ACET) min/avg/max → `ACET_US`.
- **Table V** — BCET/WCET factors relative to ACET → `FACTORS`.
- **Table VI** — number of activation patterns (periods) per cause-effect chain (1→70%, 2→20%, 3→10%) → `CHAIN_PATTERNS_SHARE`.
- **Table VII** — runnables per activation pattern (2→30%, 3→40%, 4→20%, 5→10%) → `RUNNABLES_PER_PATTERN_SHARE`.
- End-to-end latency constraint = sum of the involved periods; no cyclic period transitions within a chain.

See [`../../REPRODUCTION.md`](../../REPRODUCTION.md) for the overview and findings.
