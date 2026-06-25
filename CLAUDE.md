# CLAUDE.md

Project-level context for Claude Code. Tracked in git so it follows the repo across machines. Mirrors the load-bearing facts that would otherwise only live in per-machine `~/.claude/.../memory/`.

## Scope: only Simulator A (`src/`) is in scope

Do not work on, modify, or propose changes to `tsn_e2e_demo/` (Simulator B) or its run scripts (`run_demo.py`, `run_demo_optimized.py`, `run_dual_switch_search.py`, `dual_switch_two_ecu_spec.{md,py}`). Treat that folder as a parked archive.

**Why:** the user explicitly stated they only care about the `src/` simulator and moved every Simulator-B-related file into `tsn_e2e_demo/` to get it out of the repo root. Reopening that folder wastes their time.

**How to apply:**
- New features, visualizations, refactors, tests → land in `src/`, `examples/`, `tests/`, or `multirate_dag/` only.
- `multirate_dag/` (matrix backend) and `multirate_dag_graph/` (graph-algorithm backend + WATERS benchmark) are separate, in-scope paper-reproduction packages (see their sections below); they share no code with `src/` and must never import from / be coupled to `tsn_e2e_demo/`.
- If a request is ambiguous about which simulator, assume Simulator A and confirm before touching `tsn_e2e_demo/`.
- If a change in `src/` would require parallel updates in `tsn_e2e_demo/` to stay consistent, skip the `tsn_e2e_demo/` side and note it in the response rather than silently editing.
- The only acceptable edits inside `tsn_e2e_demo/` are mechanical moves/cleanups the user explicitly requests.

## Repo layout

```
src/                                  # Simulator A: "Layer 1" baseline (data-aware EDF + MTU frames)
  models.py                           # dataclasses for every concept (ECU, CU, Switch, Task, Job, Stream, ...)
  job_generation.py                   # hyperperiod + periodic job generation
  dag_utils.py                        # topological sort, task-chain extraction
  dependency_builder.py               # latest-previous-producer selector
  stream_builder.py                   # MTU-based frame splitting for inter-ECU deps
  tsn_scheduler.py                    # per-link calendar + earliest-feasible insertion
  edf_scheduler.py                    # non-preemptive data-aware EDF per CU + inline stream scheduling
  chain_utils.py                      # job chain reconstruction from a task chain
  layer1_synthesizer.py               # end-to-end pipeline (entry point)
  visualization.py                    # plot_topology / plot_task_dag / plot_mapping_table / plot_chain
examples/small_example.py             # Driver for Simulator A
tests/                                # pytest suite (Simulator A + multirate_dag)
multirate_dag/                        # RTAS'20 paper reproduction (single platform, NO networking) — in scope
multirate_dag_graph/                  # graph-algorithm backend of multirate_dag + WATERS'15 benchmark — in scope
cpp_benchmark/                        # C++ (upstream) matrix vs Python graph timing; clones GPL upstream+Eigen (git-ignored) — in scope
jld_pruning/                          # empirical JLD-vs-RTAS candidate-count experiments (see its section + README) — in scope
docs/papers/                          # citations for RTAS'20 + WATERS'15; PDFs ARE present in docs/papers/pdf/ + extracted text in _extracted/
REPRODUCTION.md                       # top-level overview + findings for the 3 reproduction packages
tsn_e2e_demo/                         # Simulator B — PARKED, do not modify (see scope above)
outputs/                              # Generated figures (Gantt PNGs etc.)
```

**Reproduction overview:** [`REPRODUCTION.md`](REPRODUCTION.md) ties together `multirate_dag/`, `multirate_dag_graph/`, `cpp_benchmark/` (papers, validation, complexity lens, all benchmark results).

**Entry point:** `python -m examples.small_example` (runs A→B→C task chain in 2 configs and saves overview + Gantt PNGs).
**Tests:** `python -m pytest tests/ -v`.

## Simulator A — Layer 1 baseline

**Goal**: produce one feasible design point under WCET; no optimization.

**Pipeline** (`layer1_synthesizer.run_layer1`):
1. `job_generation.generate_jobs` — periodic jobs across one hyperperiod.
2. `dependency_builder.build_dependencies` — latest-previous-producer selector per task edge.
3. `stream_builder.build_streams` — MTU-sized frames for **inter-ECU** deps only (same-ECU = instant via EDF readiness).
4. `edf_scheduler.simulate_edf` — **joint** non-preemptive data-aware EDF + inline stream scheduling, **one scheduler per CU** (not per ECU). When a producer job finishes, its outgoing inter-ECU streams are placed on the per-link calendars immediately, using the producer's actual `finish_ms` as the earliest first-hop start. Ties broken by deadline, then release, then job_id.
5. Returns `SimulationResult` with executions, deadline misses, feasibility verdict, plus the populated per-link calendars.

**Legacy conservative bound**: `tsn_scheduler.schedule_streams` still exists as a standalone utility that uses producer absolute deadline as the first-hop bound — kept for offline worst-case envelope analyses and direct tests. The main pipeline does NOT call it.

## Key design rules

- **WCET-only execution by default.** Every `Job` carries `bcet_ms`, `wcet_ms`, and `c_ms` (actual compute time, defaults to `wcet_ms` via `__post_init__`). The EDF scheduler uses `j.c_ms` — override at the job level for sensitivity studies, no scheduler changes needed.
- **No offline compute timetable.** Each CU runs non-preemptive data-aware EDF.
- **Latest-previous-producer heuristic.** For every task edge `u -> v` and every consumer job `v_j`, select the latest producer `u_i` with `release(u_i) <= release(v_j)` (fall back to `u_0`). Producers can fan out to multiple consumers.
- **No stream for local deps.** Same-ECU dependencies do not transmit; the consumer waits for the producer's `finish_ms` via EDF readiness.
- **Stream-on-finish network availability.** Streams are scheduled inline by the EDF simulator the moment their producer job finishes — the first hop's earliest start is the producer's actual `finish_ms`.
- **No detailed TSN GCL yet.** Each directed link owns a sorted reservation calendar; frame placement is earliest-feasible insertion.
- **Routes are given manually.** No routing algorithm in this version. See below.
- **Same-ECU deps generate no stream** — consumer just waits for producer's `finish_ms`.

## Routing is out of scope

This project does not implement any routing algorithm. The Layer 1 simulator does not compute paths between ECUs. Routes are always given by the user as a manual `Dict[(src_ecu, dst_ecu), Route]` and passed into `run_layer1`.

**Why:** the user explicitly scoped this out for the baseline ("我们都不做routing，默认routing是给定的"; Layer 1 spec, section 1: "For now, routes can be given manually. Do not implement routing algorithms yet.").

**How to apply:**
- Never add BFS / shortest-path / multi-path routing to `src/models.py::Network` or anywhere else.
- When adding new scenarios or examples, hand-build the `routes` dict by calling `network.get_link(src, dst)` and assembling `Route(links=(...))` tuples manually.
- If a new dependency requests a route that isn't in the table, raise a clear error (`stream_builder.build_streams` already does this).
- Do not suggest auto-routing as a "next step" or improvement.

## Compositional-property-based JLD pruning (Subproblem 1 — research design)

**Status: design / strategy the user invented, NOT yet implemented in code.** This is the planned candidate-generation+pruning approach for the *real* compute+network co-scheduling problem (the project `src/` is the Layer-1 baseline of). It is the user's own contribution, presented in the 2026-06-16 meeting slides. Capture and reason about it faithfully; do not confuse it with the RTAS'20 reproduction in `multirate_dag/` (that is single-platform, no network; this is the networked problem).

### The problem it serves (Subproblem 1 — Synthesis + Verification)

- **Given:** task DAG `G_A` (task periods, deadlines, data dependencies, task→compute-unit mapping; flows' PCP value, queues, stream size; cause-effect-chain latency bounds for **data age & reaction time**) + platform `G_P` (network topology, link rates).
- **Output:** a realizable **job DAG + TSN schedule** s.t. (a) every compute job meets its deadline, (b) every job chain satisfies its latency bound, (c) every frame transmission is scheduled on TSN links.
- **Goal is FEASIBILITY, not optimality.** The user explicitly wants *a* feasible solution, not the min-latency one. This justifies the conservative (possibly-overpruning) filter below.

### JLD pattern = the per-edge job-level dependency choice (= RTAS "arrangement", re-parameterized)

- For one data edge `τ_p → τ_c`, a **JLD pattern** decides, for **each consumer job**, which producer job's data it reads: `P_{c,p}: τ_{c,j} ← τ_{p,i}`. Multiple data edges ⇒ each edge has its own pattern (`P_{A,C}, P_{B,C}, P_{C,D}, …`).
- This is the same design knob as the RTAS'20 "arrangement", but parameterized as a per-consumer producer assignment rather than `(pre, post, psi)` counts.
- **Count per edge:** `n_p` producer jobs, `m_c` consumer jobs ⇒ free choice `n_p^{m_c}`; with **order-preserving** JLD (a later consumer cannot read an older producer version than an earlier one, `i_1 ≤ i_2 ≤ … ≤ i_{m_c}`) it drops to `C(n_p + m_c − 1, m_c)` — still exponential. Total raw combinations `= ∏_{(τ_p,τ_c)∈E} C(n_p+m_c−1, m_c)`. **Order-preserving is lossless** (confirmed by the user — no MDA-optimal pattern is excluded).

### Two load-bearing theorems (the foundation — verify against the cited papers before trusting)

1. **MRT = MDA** — Maximum Reaction Time equals Maximum Data Age for cause-effect chains (Günzel, Teper, Chen, von der Brüggen, Chen, **ECRTS 2023**, DOI 10.4230/LIPIcs.ECRTS.2023.10). ⇒ reason only about **MDA**; reaction time follows.
2. **Compositional property** — a chain's end-to-end latency is **upper-bounded by the sum of its components' latencies** (Günzel, Chen, Ueter, von der Brüggen, Dürr, Chen, **RTAS 2021**, DOI 10.1109/RTAS52030.2021.00012): `MDA(E) ≤ Σ_j MDA(E_j)` (same for MRT). **The operative decomposition is per-edge** (each data edge = one 2-task component; the user said "按 slide 7 来做"): `MDA(E) ≤ Σ_{e∈E} MDA(e)`. (Slide 6's `E_1=τ_1..τ_k`, `E_2=τ_{k+1}..τ_n` notation reads vertex-disjoint and would drop the connecting edge; ignore that and use the per-edge form of slide 7.)

### Per-edge worst-case MDA upper bound `MDĀ(e, p_e)`

- The schedule is not generated yet, so the exact MDA is unknown. Compute a **conservative worst-case MDA upper bound from job release times and deadlines only**.
- **It already includes network delay** (confirmed): because the JLD reasoning is done over each job's `[release, deadline]` window, and any network transmission time is contained within those windows, `MDĀ` does not need a separate stream-delay term — inter-ECU edges are covered.
- **`MDĀ(e, p_e)` depends only on edge `e`'s own pattern**, not on other edges' choices (confirmed). This independence is what makes the budget propagation and B&B lower bound below admissible.

### Certification (sufficient condition — slide 7)

For a chain `E` with one pattern per edge `P_E = {p_{e_1},…,p_{e_k}}`: by the compositional property and the per-edge bound,
`MDA(E) ≤ Σ_j MDA(e_j) ≤ Σ_j MDĀ(e_j, p_{e_j})`.
**Therefore if `Σ_j MDĀ(e_j, p_{e_j}) < L_E`, the combination is guaranteed to satisfy the chain bound `MDA(E) < L_E`.** This is **sufficient, not necessary**: it can prune patterns whose *true* MDA is fine but whose conservative bound exceeds `L_E` (false negatives). The user accepts this — goal is a feasible solution, not the optimum.

### Budget-induced candidate producer set (slides 8–9) and the mandatory/optional/impossible consumer trichotomy (discussion result)

- **Min-MDA pattern per edge:** `p_e^min = argmin_{p_e} MDĀ(e, p_e)` — intuitively each consumer reads the **latest producer that could possibly be used** (freshest ⇒ smallest age).
- **Producer timing-feasibility test (slide 8):** producer `P_i` is usable by consumer `C_j` if `r(P_i) + WCET(P_i) < d(C_j) − WCET(C_j)`.
- **Per-edge MDA budget:** `B_e = L_E − Σ_{e'≠e} MDĀ(e', p_{e'}^min)` — "even if every other edge takes its best pattern, edge `e` may not exceed `B_e`." During generation keep only patterns with `MDĀ(e, p_e) < B_e`.
- **Per consumer `C_j` the budget + timing give a producer window.** Three regimes (the discussion nailed this down):
  - **Mandatory** — some producer is *guaranteed* done before `C_j` releases (`d(P_i) ≤ r(C_j)`). `C_j` **must** read a producer. Window `[P^oldest(C_j), P^latest(C_j)]`, **no empty option**. `P^latest` = freshest timing-feasible producer (slide-8 test); `P^oldest` = oldest producer still within budget `B_e`.
  - **Optional** — no producer is guaranteed done, but some producer is *possibly* available. `C_j` **may** read a producer **or read nothing**. Window `[P^oldest(C_j), None]`: same budget floor `P^oldest`, but the upper end is **`None`** (read-nothing) instead of a concrete `P^latest`, because "read nothing" is the freshest / zero-age extreme. **The intermediate concrete producers are still candidates** — `None` is appended as the *top* of the ordered candidate list (the user confirmed reading "A": `{P^oldest, …, possibly-available producers, None}`), not a two-endpoint-only choice.
  - **Impossible** — no producer can possibly be available ⇒ forced empty (reads nothing).
- **Boundary effect:** optional/free consumers appear at the **start of the hyperperiod**, and there are *more* of them when the **consumer is faster than the producer** (consumer period < producer period): every consumer releasing before the first producer's guaranteed completion `d(P_0)` is free. So the effective `m_c` in the count is the number of *constrained* consumers; each optional consumer adds one extra `None` branch.
- **⚠ IMPLEMENTATION REVISION (2026-06-24): the `jld_pruning/` code DROPPED the Optional category.** Reason (user found the bug): the slides gate Mandatory on "producer guaranteed done before the consumer's **release** `d(P_i) ≤ r(C_j)`", which made *whole edges* land in Optional at small HP (harmonic, where HP = max period), so the min-MDA pattern read `None` everywhere and `MDĀ_min(e) = 0` for those edges — collapsing harmonic's certifiability and making "harmonic ≠ non-harmonic" mostly an artifact. The fix gates on **feasibility at the consumer's DEADLINE** instead (a consumer executes in `[release, deadline]` and reads the freshest producer done by its deadline). So the trichotomy collapses to **two** cases: **reads** (∃ feasible producer, `p_latest ≥ 0`, = Mandatory) / **impossible** (`∀i: r(P_i)+W_i > d(C_j)−W_j`, reads nothing). No Optional / no `None` except impossible. This is **swappable** — `jld_pruning_core.CONSUMER_POLICY` / `classify_consumer(..., policy=)`: `"feasible"` (default, new) vs `"guaranteed"` (legacy slide behavior, kept for rollback). The user may revisit this, so keep it pluggable. Effect: `MDĀ_min(20→40)=20`, `(40→10)=40` (was 0); harmonic chain `k = Σ MDĀ_min/Σperiod` rises ~0.20→0.80, ≈ non-harmonic.

### Combination-level pruning = incremental branch-and-bound (slide 10)

- Combine per-edge candidate patterns into a full job-level DAG while tracking the **accumulated MDA upper bound per chain**.
- **Prune a partial combination** as soon as `Σ_{e∈selected} MDĀ(e, p_e) > L_E` — no completion of it can be certified.
- **Stronger (admissible) prune:** `Σ_{e∈selected} MDĀ(e, p_e) + Σ_{e∈remaining} MDĀ(e, p_e^min) > L_E` — even if every remaining edge takes its min-MDA pattern it cannot be certified ⇒ cut the whole subtree. (`Σ p_e^min` is a valid lower bound *because* `MDĀ` is per-edge-independent.)
- Search shape: **generate edge candidates → combine → prune partial combinations early.**

### After pruning (slide 11) — what survivors guarantee, what they don't

- Every surviving candidate job DAG satisfies `Σ_{e∈E} MDĀ(e, p_e) < L_E`, so **if it is schedulable, all its job chains are guaranteed `MDA < L_E`** (and by MRT=MDA, reaction time too).
- But only the **compositional MDA condition** is established; **schedulability under data-aware EDF and TSN frame feasibility are NOT yet checked** ⇒ survivors still go through a per-candidate schedulability + network check.

### How this fits the rest of the repo

- This attacks the **N (candidate-count)** factor of `total = N × C` via latency reasoning + B&B; the `multirate_dag_graph/` graph-algorithm work attacks the **C (per-candidate analysis cost)** factor. **Orthogonal and composable.**
- It is the concrete answer to the standing question "can a structural property cut the permutation explosion?" — the compositional property supplies an **admissible lower bound** enabling branch-and-bound. Worst case is still exponential (B&B), but it prunes massively and is *sound for feasibility* (never certifies a chain that violates its bound), at the cost of completeness (may discard truly-feasible-but-not-certifiable candidates).

## `jld_pruning/` — empirical JLD-vs-RTAS candidate-count experiments (in scope)

Scripts that **count** how many candidates the compositional JLD pruning leaves vs RTAS'20's arrangement count. Created 2026-06-23. Self-contained; depends only on `multirate_dag/` (for the faithful RTAS enumeration). Has its own [`jld_pruning/README.md`](jld_pruning/README.md). The full session reasoning is below — read it before re-running or trusting any single figure, because the verdict is **setup-dependent**.

### Layout (reorganized 2026-06-23 into subdirectories)
```
jld_pruning/
  jld_pruning_core.py     # shared counting engine (stays at top; every script imports it)
  singlechain/            # ONE long chain = whole task path
  multichain/             # several chains over a shared-task DAG, N=5..12  ← newest
  legacy/                 # older harmonic / nonharmonic / sim / WATERS probes
```
Each subdir script adds the parent dir (`jld_pruning/`) to `sys.path` so `import jld_pruning_core` works; `legacy/jld_pruning_sim.py` adds the repo root too (for `multirate_dag*`).

### Files
- `jld_pruning_core.py` — the counting engine (no experiment of its own): per-edge MDĀ histogram, budget windows (slides 8–9), combination-level convolution count (slide 10), and `rtas_arrangement_count()` (the **faithful** RTAS count, see below). Everything imports from here; `run(period_fn, ns)` is period-agnostic. **Was named `jld_pruning_scaling.py`** — renamed because "scaling" read as harmonic and confused vs `nonharmonic`.
- **`singlechain/`** — single chain = whole task path `T0→…→T_{N-1}`. Each task's period drawn **independently at random** from a pool; short chains with `P^N ≤ REPS` distinct realisations are **enumerated exactly** (`sample_chains`), else sampled.
  - `jld_pruning_singlechain_jld.py` — **the main figure**: harmonic vs non-harmonic, JLD vs RTAS, JLD over the **global HP** (geo-mean over REPS chains/N). → `figures/singlechain_jld.png`.
  - `jld_pruning_singlechain_jld_homogeneous.py` — same but JLD counted **per super-period** (HP-independent, RTAS-matched basis). Legend "JLD compositional + homogeneous". → `figures/singlechain_jld_homogeneous.png`.
  - `jld_pruning_singlechain_jld_combined.py` — RTAS + JLD(HP) + JLD+homogeneous on one figure. → `figures/singlechain_jld_combined.png`.
  - `jld_pruning_singlechain_jld_alpha.py` — **sweeps the latency tightness α** (`L_E = α·Σ periods`, α=1.0→0.4); JLD drops and crosses below RTAS as α tightens. → `figures/singlechain_jld_alpha.png`.
- **`multichain/`** — several cause-effect chains over **one task DAG, sharing tasks/edges**. Has its own [`multichain/README.md`](jld_pruning/multichain/README.md).
  - `multichain_cases.py` — 8 hand-built DAG cases **N=5..12** (a ladder of "diamonds" `a→{b,c}→d` + side branches), defined by **edges only**. Each case's **`chains` = the COMPLETE set of source→sink paths** (`all_paths`, NOT a hand-picked subset — the user insisted "有几条算几条"), so the chain count is structure-determined: **2,2,4,4,5,8,12,15** for N=5..12 (three diamonds ⇒ 2³=8). **Draws all 8 in one grid** (busy cases show 3 example chains + the total count). → `figures/multichain_dags.png`.
  - `multichain_jld.py` — counts RTAS / JLD(HP) / JLD+homogeneous(per-SP) per case (geo-mean over random period assignments). Because one edge can sit on several chains, it uses a **joint branch-and-bound DP** over all edges tracking each chain's accumulated MDĀ sum (prune when any chain ≥ its `L_E`) — convolving one chain in isolation is wrong when edges are shared. → `figures/multichain_jld.png`. **Finding: JLD+homogeneous(per-SP) sits well below RTAS in both regimes; global-HP JLD blows up for non-harmonic (HP-explosion artifact)** — same story as single-chain.
  - `multichain_jld_alpha.py` — α-sweep (1.0,0.9,0.8,0.7), global-HP JLD vs α-independent RTAS, floor-to-1 geo-mean (monotone in α). → `figures/multichain_jld_alpha.png`. **Caveat:** the global-HP heterogeneous count is extremely heavy-tailed for non-harmonic (one assignment can be 1, another 1e60+), so the geo-mean magnitude is noisy across N/seed (a "rise-then-fall" wiggle that is sampling noise + per-case structural differences, NOT a real trend). The homogeneous basis or the median is the robust alternative.
- **`legacy/`** — `jld_pruning_harmonic.py` / `jld_pruning_nonharmonic.py` (harmonic tent path / cycled pool tables), `jld_pruning_plot.py` (scaling line chart → `legacy/figures/jld_pruning_lines.png`), `jld_pruning_waters.py` (WATERS-style attempt, **parked/WIP**; tasks not shared, small pool), `jld_pruning_sim.py` (earliest 3-ladder-case per-edge probe).

### The MDĀ used (a guess the user accepted — not derived from a paper)
`MDĀ(e, p_e) = max over consumers reading a producer of [ d(C_j) − r(P_{i(j)}) ]` (release-to-deadline span; None-reads = 0). Feasibility (slide 8): `r(P_i)+W < d(C_j)−W` (W=1). The compositional count = #JLD combinations with `Σ_e MDĀ(e) < L_E`, via convolving per-edge MDĀ histograms (no enumeration of the huge per-edge sets). Swapping the real MDĀ shifts numbers, not structure.
**Consumer classification is now feasibility-gated (see the "IMPLEMENTATION REVISION" bullet above):** a consumer reads iff a feasible producer exists by its deadline (no Optional/`None` except genuinely impossible). Swappable via `CONSUMER_POLICY` (`"feasible"` default / `"guaranteed"` legacy).

### The faithful RTAS count (paper eqs 11–16) — a real correction made this session
RTAS candidate count = `∏_edges (per-edge arrangement count)`. Per edge `Tx≤Ty`: super-period `SP=lcm(Tx,Ty)` holds `SP/Ty` slow jobs; slow job `s` interacts with `Q_s∈{q,q+1}` fast jobs (eqs 11–12, activation-window overlap, `q=⌈Ty/Tx⌉`); **per-edge count = `∏_s (Q_s+1)(Q_s+2)/2`** (eq 14 full / ψ-included, eq 16 product over the super-period's slow jobs). Harmonic = 1 slow job/SP → `(q+1)(q+2)/2`. **An earlier version applied ONE arrangement to all slow jobs (`q=min`) and badly under-counted non-harmonic** (e.g. edge 12→20 has slow-job groups [2,3,2] → faithful 6·10·6=360, old min-q gave 6). The fix is now in `rtas_arrangement_count`. ψ=0 (`(q+1)` per slow job) is the upstream C++ family; default is the paper's full.

### Load-bearing findings / corrections (do not re-learn the hard way)
- **RTAS is HP-independent; JLD grows with HP.** RTAS depends only on period *ratios* (q per edge); the heterogeneous JLD space depends on job counts `= HP/period`. So **small HP ⇒ JLD prunable below RTAS (JLD wins); large HP ⇒ JLD too big (JLD loses)**. HP is set by the period choice.
- **The HP dependence was an unfair-counting artifact (fixed in the `_homogeneous` script).** I was counting JLD over the *global hyperperiod* (all `HP/Tc` consumers) while giving RTAS the *per-super-period* (homogeneous, eq 16) treatment — apples-to-oranges. By RTAS'20's homogeneous-dominance argument the same reduction applies to JLD: keep only the **homogeneous** (SP-periodic) JLD patterns — the same dominance class RTAS keeps. Counted on this fair basis, **JLD compositional sits BELOW RTAS in both harmonic and non-harmonic**, and the global-HP version is kept (`singlechain_jld.py`) only as the apples-to-oranges heterogeneous baseline.
- **The homogeneous count MUST be a strict SUBSET of the heterogeneous count — `JLD+homogeneous ≤ JLD` is a hard invariant** (a homogeneous pattern *is* a heterogeneous one plus the repeat constraint; user enforced this). An earlier `_homogeneous` implementation counted each edge over its own isolated `SP` with the t=0 boundary (first consumer optional/None) and **within-block ages only** — that re-introduced spurious None branches and *under-counted the data age* (a steady-state consumer reads across the super-period boundary, a larger age), so after the `Σ MDĀ < L_E` filter the homogeneous count could **exceed** the heterogeneous one (invariant violated). **Fix (`jld_pruning_core.homog_edge_histogram`):** count the homogeneous patterns as the SP-periodic subset on the **same basis as `edge_histogram`** (consumers over the global HP) — restrict to one **steady-state** super-period block (the 2nd), with the cross-boundary **wrap-around** read (`i_last ≤ i_first + n_SP`) and the true steady-state ages, no None. Then every homogeneous pattern is one of the heterogeneous patterns *with the same MDĀ*, so it is bucket-wise ≤ ⇒ ≤ after any filter and after the multichain joint B&B. When the HP holds only ONE super-period of an edge (`K=1`) homogeneous == heterogeneous (returns the hetero histogram). Verified 0 violations over 400 (edge,budget) combos and 4086 single-chain / all multichain cases.
- **heterogeneous (JLD) vs homogeneous (RTAS) is the crux.** JLD = order-preserving *per-consumer* choice (`∏ C(n_p+m_c−1, m_c)` raw); RTAS = the dominance-reduced *homogeneous* arrangement. JLD's space is inherently larger, so at a loose `L_E` the compositional count can exceed RTAS even though it only keeps certifiable combos.
- **Whether JLD beats RTAS is genuinely setup-dependent** (period pool, HP, and how tight `L_E` is). Early "JLD wins" results were on a small-HP cycled pool with an *inflated* `L_E`; clean random-pool runs (REPS≥100) show JLD ≥ RTAS in both regimes with the gap merely narrower for non-harmonic. Do not claim a blanket "JLD wins."
- **`L_E` conventions matter and are easy to get wrong.** `run()` uses `L_E = α · sum(per)` = **sum over all tasks (counts repeats)**, NOT sum of distinct periods. The WATERS benchmark bound is `Σ(distinct involved periods)` (e.g. 3×10ms + 2×20ms ⇒ 30 = 10+20). Cycled-period scripts therefore use an *inflated* (looser) `L_E`; `compare.py` (distinct/random) is closer to sum-of-distinct. α=1 = the benchmark bound, which is the **loose** end (often near the feasibility floor); JLD only undercut RTAS at α<1 in the old runs.
- **Conservativeness ⇒ certifiability cliff.** Too-tight `L_E` makes `Σ MDĀ < L_E` reject feasible chains (false negatives), worse for non-harmonic.
- **"harmonic barely collapses, non-harmonic collapses fast at α<1" was largely an ARTIFACT of the old `"guaranteed"` consumer gate** (small harmonic HP ⇒ whole edges Optional ⇒ `MDĀ_min=0` ⇒ artificially low `k = Σ MDĀ_min/Σperiod` ⇒ stays feasible). With the corrected feasibility gate, harmonic `k` rises to ≈ non-harmonic (~0.8), so harmonic also collapses at tight α. The critical tightness is `α* ≈ k`: a chain keeps ≥1 certifiable combination iff `α > k` (because `L_E=α·Σperiod` must exceed the cheapest total age `Σ MDĀ_min = k·Σperiod`). `k` rises with N (→ a feasibility cliff as N grows for any fixed `α<k`). NOTE: the `_alpha` figure's geo-mean drops zero-count chains, so its tight-α tail is over a shrinking, biased survivor set (noisy/turns down) — not "fewer candidates per chain".
- **log-axis caveat:** the count curves look "linear" because the y-axis is log — a straight line on log-y *is* exponential growth (`∏` of per-edge factors). That is expected, not a bug.

### WATERS'15 facts (from the PDF in `docs/papers/pdf/`, Sec. IV-E / Tables VI–VII)
30–60 critical cause-effect chains per system; each spans **1–3 distinct activation patterns** (70/20/10%), 2–5 runnables per pattern; **L_E = sum of the involved distinct periods**; **no cyclic period transitions** (e.g. 10→20→10 forbidden); multi-pattern chains are usually time-sync↔angle-sync. **The user rejects "no cyclic transitions" for this project** — in the compute+network problem each task has its own period independent of the others, so chains may revisit/repeat periods (hence `compare.py` draws each task's period at random from the pool).

### Status / open items
- `compare.py` is the live figure; verdict still pool-sensitive. Next candidates: a **JLD÷RTAS ratio panel** (ref line at 1.0) and a **sweep over several non-harmonic pools** to test robustness.
- WATERS multi-chain (`jld_pruning_waters.py`) is parked until a single shared-task-pool model is defined.
- No commit/push unless the user asks.

## `multirate_dag/` — RTAS'20 paper reproduction (in scope, no networking)

A self-contained Python reproduction of **Verucchi, Theile, Caccamo, Bertogna, "Latency-Aware Generation of Single-Rate DAGs from Multi-Rate Task Sets", IEEE RTAS 2020** (DOI 10.1109/RTAS48715.2020.00023). Original C++ tool: https://github.com/mive93/multi-rate-DAG. This is **the paper that inspired `src/`**, but on a *single multi-core platform with NO network*. Kept deliberately separate from `src/`; shares no code.

**Why it exists:** `src/` ≈ this paper **+ a TSN network layer − the paper's DAG candidate-generation/optimization**. The reproduction lets the two be compared, and gives `src/` a future on-ramp to (a) formal data-age / reaction-time analysis and (b) job-arrangement *optimization* instead of the single latest-producer heuristic.

### Deep understanding of the paper (the load-bearing ideas)

- **Input → output.** Multi-rate periodic task set `tau_x = (WC, BC, T, D)` with data edges + per-chain latency bounds → a single-rate DAG `(V, E, HP)` where `V` = all job instances over one hyper-period `HP = lcm(T_x)`, `E` = job-level precedence edges. The whole application becomes ONE DAG.
- **Two latency metrics.** *Data age* = how long an input keeps influencing the output (freshness); = LFT(last reaction) − EST(start). *Reaction time* = how fast a new input first reaches the output; = LFT(first reaction) − EST(start). `react(i→j)` ⇔ `j` is a DAG-descendant of `i` **OR** `EST_j ≥ LFT_i` (the latter carries reactions across hyper-periods, since the schedule repeats with period HP).
- **The method generates MANY DAGs, then picks the best.** Job-level dependencies are not fixed by a heuristic; instead every valid *job arrangement* `A(pre, post, psi)` (how many jobs of the faster task run before / parallel-to / after each slower-task job, `pre+post+psi = q`) is enumerated. Each combination across data edges = one candidate DAG. Survivors (no cycle, longest WCET path ≤ HP, schedulable, meeting latency bounds) are scored by weighted end-to-end latency and the best is chosen. This is why it beats a one-shot heuristic on latency, at exponential cost.
- **Permutation-space reduction:** only *homogeneous* arrangements (same per-super-period pattern) are kept — proven to dominate heterogeneous ones for latency variability.

### Coding implementation — the matrix computation (paper Sec. IV)

A DAG over `n` nodes is a 0/1 adjacency matrix `T` with **row = source** convention: `T[i][j] == 1` ⇔ edge `i → j`. (The paper's prose uses the transpose "column-row" form; its *printed* matrices read row = source, which is what we match.) All in `multirate_dag/boolean_matrix.py`:

- **Boolean product** `C = AB`, `c[i][j] = OR_k (a[i][k] AND b[k][j])` (eq. 1–2).
- **Transitive closure** `D = (T | I)^n & ~I` (eq. 6) via exponentiation-by-squaring, diagonal cleared. `D[i][j]=1` ⇔ path `i → j` (`j` is a descendant). Used for reachability + reduction.
- **Transitive reduction** `Tr = T & ~(T · D)` (eq. 18) — removes a direct edge `i→j` when `i` already reaches `j` in >1 step. 4th generation stage.
- **Cycle detection** via state propagation `x_{k+1} = T x_k` from `x0 = 1` (eq. 7): an acyclic graph is all-zero after ≤ n steps; leftover 1s ⇒ cycle.
- **Longest WCET path** via max-product fixed point `v = maxProduct(T, v + c)` (eq. 9–10): `v[i] + c[i]` is the heaviest path through `i`; if `> HP` the DAG is pruned.
- **Timing attributes** (in `dag.py`, paper Sec. VI): `EST_i = max(offset_i, max_{j→i}(EST_j + BC_j))`, `EFT_i = EST_i + BC_i`, `LFT_i = min(absDeadline_i, min_{i→j}(LFT_j − WC_j))`, `LST_i = LFT_i − WC_i`, solved by fixed-point iteration.

### Two deliberate simplifications (and why they are safe)

1. **No synchronization/dummy nodes.** The paper inserts σ (WC=BC=0) + δ (WC=BC=timestamp gap) nodes to build a "time skeleton" so that each job's release/deadline window *emerges* from the same matrix propagation. We instead store the window directly on the job (`Node.offset`, `Node.abs_deadline`) and clamp in `compute_timing`. This is **equivalent for every quantity we report**: EST/LST/EFT/LFT come out identical (the dummy gaps are built so `σ_t.EST = t` exactly = the offset clamp); cycle detection is unaffected (the skeleton is acyclic); and the *only* reachability the skeleton adds — "i finishes before j's window" — is exactly recovered by the `EST_j ≥ LFT_i` clause in `react` (since `absDeadline_i ≤ offset_j ⇒ EST_j ≥ LFT_i`). Net effect on the intermediate `D` matrix: ours has fewer 1s, but `D` is never an output. The only looser part — the longest-path pre-filter omits forced-idle-gap time — cannot let an infeasible DAG through, because Algorithm 2 re-enforces EST/LFT exactly.
2. **Non-harmonic permutations approximated.** Harmonic pairs (`Ts % Tf == 0`, e.g. Example 1) are reproduced exactly. For non-harmonic pairs, interacting fast jobs are found by activation-window overlap (eqs. 11–12) and the extra `q+1` job is absorbed into the parallel bucket — a documented homogeneous policy, not the paper's full non-harmonic enumeration.

### Module map & entry points

`models.py` (system model), `boolean_matrix.py` (Sec. IV math above), `dag.py` (`SingleRateDAG` + timing), `generation.py` (4-stage generation: replication → sync-as-bounds → permutation arrangements → reduction), `latency.py` (`find_reactions` = Alg. 1, `data_age`, `reaction_time`), `schedulability.py` (`schedule_dag` = Alg. 2 list scheduler + schedule extraction), `pipeline.py` (`synthesize`: generate → prune → filter → select min weighted latency), `example_paper.py` + `README.md`.

- Run: `python -m multirate_dag.example_paper`  •  Tests: `python -m pytest tests/test_multirate_dag.py -v`
- **Validated against paper Example 1** (`T0=(7,5,10,10), T1=(13,10,30,30), T2=(10,8,30,30)`, chain `{T0,T1,T2}`, max age < 50): matrix `T` (Fig. 3c), `Tr` (Fig. 3d), Table I timing, longest path = HP = 30, **data age = 30, reaction = 50**, schedulable on 2 cores, `10×3 = 30` candidates generated.

### `multirate_dag_graph/` — graph-algorithm backend + WATERS benchmark

`GraphDAG` reimplements the same analysis with **classic graph algorithms** instead of matrices (Kahn topo-sort cycle test `O(V+E)`; reverse-topo descendant union for reachability; per-node test for transitive reduction; topo DP for longest path; one forward + one backward topo pass for EST/LFT). It is **duck-type compatible** with `SingleRateDAG`, so the identical pipeline runs on either backend: `generate_dags(..., dag_factory=GraphDAG)` / `synthesize(..., dag_factory=GraphDAG)` (the matrix package was made backend-pluggable via a `dag_factory` param defaulting to `SingleRateDAG`). `waters.py` generates realistic task sets from the **WATERS'15 BOSCH benchmark** (period/ACET/factor/chain tables) + `build_single_dag` (replication + latest-producer wiring, avoiding the exponential candidate enumeration). `benchmark.py` times both backends, cross-checks identical results, and sweeps DAG size.

- **Key finding:** results are **bit-for-bit identical** between backends; the matrix formulation is `~O(n³)` and becomes impractical past a few hundred job nodes in pure Python, while the graph backend stays in tens of ms into the thousands of nodes. Measured (pool `[10,20,50,100,1000]`): n=211 → **273×**, n=441 → **433×** total speedup; the two non-matrix ops in the matrix package (timing fixed-point, latency reaction-walk) show only ~1–12×, as expected. So it's a constant-factor/implementation story, not correctness — see [`multirate_dag/README.md`](multirate_dag/README.md) discussion of when the matrix view earns its keep (uniform primitive, all-pairs, bitset/BLAS vectorization).
- Run: `python -m multirate_dag_graph.benchmark`  •  Tests: `tests/test_multirate_dag_graph.py` (7). Full suite: 47 passing.

### `cpp_benchmark/` — upstream C++ matrix vs our Python graph (the decisive test)

`build.sh` clones the **upstream author's actual C++ code** (github.com/mive93/multi-rate-DAG, GPLv2) + Eigen (both git-ignored) and compiles `bench.exe` (g++ -O2) reusing their real Eigen-backed `DAG` matrix ops (`isCyclic`, `createMats`=closure, `checkLongestChain`, `transitiveReduction`). `compare.py` exports each WATERS DAG and times it three ways on the identical graph: **C++ matrix vs Python matrix vs Python graph**, cross-checking results agree.

- **Finding (corrects an earlier hand-wave):** C++ matrix beats Python matrix by only ~8–40× (same algorithm, language constant factor — and Eigen does *not* vectorize integer matmul, so it's not even the matrix method at its best). But **our pure-Python graph backend beats the optimized C++ matrix backend on every op, from n≈180 upward**: closure ~49× faster at n=213 → ~1587× at n=1285; transitive reduction ~28× → ~695×. The asymptotic `O(V+E)` vs `O(n³)` advantage dominates the C++-vs-Python constant factor. **Conclusion: for this analysis, algorithm choice dominates language choice** — slow language + right complexity beats fast language + wrong complexity. So the earlier claim that "the matrix-vs-graph gap is mostly a Python penalty C++ would erase" was wrong.
- Requires a C++14 compiler (tested MinGW g++ 8.1) + git; `compat.h` shims two SSE intrinsics missing on g++ < 9. See [`cpp_benchmark/README.md`](cpp_benchmark/README.md).
- **Script suite** (all in `cpp_benchmark/`, results saved to `results_*.{csv,json}`): `bench.exe`+`compare.py` (per-DAG, 4 matrix ops, scaled by tasks), `synth.exe`+`synth_compare.py` (end-to-end "find optimal DAG", task-scaled, with a `psi0` switch aligning candidate spaces and a `--double` flag for the upstream chain quirk), `latcheck.py` (proves C++ `getLatencyInfo` == our `find_reactions` bit-for-bit), `bench_waters.py` (verucchi-5t-15c + WATERS task-level configs), `bench_scaling.py` (scale tasks/edges/chains; large-HP geometric-ladder variant for big DAGs). The taskset-file format includes a precedence-edge section; `synth.cpp` skips single-task chains (no inter-task latency).
- **Headline finding:** end-to-end cost = (#candidates ≈ 3^edges) × (per-candidate: matrix O(n³) vs graph O(V+E)). So matrix/graph ≈ n² × language-constant — small DAGs ⇒ C++ matrix wins (language), big DAGs ⇒ Python graph wins (algorithm); the per-DAG `compare.py` shows graph beating even C++ matrix from n≈180 up (102× at n=203, 1125× at n=800). Latency algorithm verified identical. The upstream code enumerates `q+1` arrangements/edge (no parallelism) vs the paper's `(q+1)(q+2)/2`.

## Concept glossary

| Concept | Definition |
| --- | --- |
| **ECU** | Compute node hosting one or more computing units. Runs tasks. |
| **Computing Unit (CU)** | One scheduling domain inside an ECU. **EDF is per CU**, not per ECU. |
| **Switch** | Network node that only forwards frames; runs no tasks. |
| **Directed Link** | One direction of a physical Ethernet connection. A bidirectional connection is two directed links. |
| **Route** | Ordered list of directed links from source ECU to destination ECU. |
| **Task** | Periodic computation template: `period, BCET, WCET, deadline, ECU/CU, output sizes per successor`. |
| **Task DAG** | Directed acyclic graph of tasks; edges are data dependencies. |
| **Task Chain** | A path in the task DAG, e.g. `A -> B -> C`. |
| **Job** | One periodic instance of a task within the hyperperiod (e.g. `A_0`). Carries `bcet_ms`, `wcet_ms`, and `c_ms` (actual compute time, defaults to WCET). |
| **Job-level Dependency** | A selected producer-job → consumer-job pair derived from a task edge. |
| **Intra-ECU dependency** | Producer and consumer share the same ECU; **no stream**. Consumer waits for producer's finish. |
| **Inter-ECU dependency** | Producer and consumer on different ECUs; produces a stream. |
| **Stream Instance** | A logical transmission tied to one inter-ECU dependency. |
| **Frame** | One MTU-sized fragment of a stream. Walks its route hop-by-hop. |
| **Job Chain** | A concrete realization of a task chain — one job per task, traced **backward from a sink job**. Each sink job corresponds to one job chain. |
| **Job Chain Set** | All job chains realizing one task chain over the hyperperiod. |
