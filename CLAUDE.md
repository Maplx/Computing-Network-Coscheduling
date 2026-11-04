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

### ⚠ 07-28 EJLD framework (NEW — supersedes the old single-sided pruning below for future work)
From the user's 07-28 meeting slides (`07-28.pdf`), implemented in **`jld_pruning/ejld_core.py`** (new file; old scripts left untouched as the record of the old framework):
- **Terminology:** `ejld` = the old "pattern" (per-edge consumer→producer mapping, `class EJLD`); `EJLD set` = per-edge candidate set; `gjld` = one ejld per edge (= candidate job DAG).
- **DA definition CHANGED:** implicit communication (read=start, write=finish); chain DA = **`f(C_{j+1}) − s(P_i)`** (finish of the NEXT sink job − start of source; full Günzel MDA, not reduced). `DA_UB = d(C_{j+1}) − r(P_i)`; `LS_i = min(d(P_i)−W, d(C_first reader)−2W)` (shared producer bound by its EARLIEST reader — user-caught correction #1).
- **DA_LB corrected again (user-caught #2, the "42" example):** the next sink C_{j+1} must wait for **its own producer** (per the same ejld), and at the HP boundary the schedule **repeats periodically** so the last consumer's next sink = next-HP C_0 = this-HP C_0 shifted by hp. Per-chain: in-HP `DA_LB = max(r(C_n)+W−LS_i, [r(P_{i*})+2W−LS_i if i*≠i], 3W)` (i* = reads[j+1]); wrapped `DA_LB = max(hp+W−LS_i, [hp+r(P_{i0})+2W−LS_i if i0≠i], [hp+2W if i0=i], 3W)` (i0 = reads[0]; coupled case = the 42: pushing P_i late pushes C_0 late too). Anchor: 20→20 hp=40, reads=(0,0) → (UB,maxLB,minLB) = **(60, 42, 3)**; reads=(0,1) → (40, 4, 4). The DP settles chain j when consumer j+1 chooses, and carries reads[0] in its state.
- **Per-ejld triple:** `DA_max^UB` (UB on largest chain DA under any schedule), `DA_max^LB` (LB on largest), `DA_min^LB` (LB on smallest).
- **Extended compositional property (user's own extension, verified):** per-edge OVERLAPPING segments; identity `DA(E) = ΣDA(seg) − Σ_junc (f(τ_{k,q+1})−s(τ_{k,q}))` with overlap ∈ `[2WCET_k, 2T_k]` ⇒ `DA_max(E) ≤ Σ DA_max(e) − 2Σ_junc WCET` and `DA_max(E) ≥ DA_max(e_q) + Σ_{e≠q} DA_min(e) − 2Σ_junc T_k` (any pivot q). Cross-edge timing consistency is NO LONGER an issue — junction constants absorb it; per-edge quantities only need to be schedule-independent bounds.
- **Pipeline:** (A) build per-edge EJLD sets (order-preserving + feasibility) → (B) edge-prune: ejld impossible if `DA_max^LB(p) + Σ_{e'} min DA_min^LB − 2ΣT_junc ≥ L` for some chain (fixpoint iterate) → (C) gjld-level: **impossible** if `max_pivot[DA_max^LB(p_q) + Σ_{e≠q} DA_min^LB(p_e)] − 2ΣT_junc ≥ L` (uses the gjld's own chosen ejlds); **certified** if `Σ DA_max^UB(p_e) − 2ΣWCET_junc < L` for all chains (schedulable ⇒ latency guaranteed). Middle = undecided → needs schedule+check. certified ⊆ surviving (proved).
- **⚠ LOCAL-EDGE FRESHNESS FLOOR (`DataEdge.p_oldest`, `ejld_core.FRESHNESS_POLICY`, added 09-14 on the user's observation "we generate many pairs that can't be realized — P_0 feeding the last consumer, that data is long overwritten"). The set construction was ONE-SIDED**: `p_latest` only asked "can P_k finish before C_l's latest start", never "is P_k's value still THERE". On a local (same-ECU) edge the value lives in a shared register and dies when P_{k+1} writes, at the latest at its deadline; the consumer reads at its start, at the earliest at its release ⇒ **realizable only if `(k+2)·Tp ≥ l·Tc`** (`>` under `"strict"`). Independent of the WCETs, and **no JLD can rescue a violation** (P_{k+1} cannot be pushed past its own deadline) ⇒ sound. This is exactly Becker RTCSA'16 Eq. (1)'s second conjunct (`Rmin(C_l) < Dmax(P_k)`), which we had never implemented. **Policy knob `FRESHNESS_POLICY`: `"loose"` (DEFAULT, keeps the `=` tie — never discards a realizable ejld, and if the consumer in fact latches the newer value the true age is only smaller so every DA_UB stays sound) / `"strict"` / `"off"` (legacy).** The tie matters enormously on harmonic edges (every comparison there IS a tie): 10→10 @hp300 = 3.8e15 (off) / 9.6e11 (loose) / 5.4e8 (strict). **Per-edge locality lives on `DataEdge.local` (default True); REMOTE edges must use `local=False`/"off"** — there the consumer's copy is refreshed on FRAME ARRIVAL, so the overwrite instant is `f(P_{k+1}) + network delay`, unknown at set-build time. The three `gcl_*` scripts set `FRESHNESS_POLICY="off"` module-wide (their chains are remote; `seg_two`/`seg_one` don't take locality yet) and still reproduce raw=294. `paper45_core` carries an independent mirror defaulting to `"off"` (paper fidelity); `verify_paper45.py` forces both modules to `"off"` — without that its cross-check compares different sets and the pair-slack report shifts (+14.0/+16.0 → +13.8/+15.9).
  - **Verified:** independent brute force ≡ `count_ejlds`/`build_ejld_set` on 13 edges × 3 policies (39/39); `edge_triple_histogram` DP twin bucket-identical 13/13; `ejld_pair_hist` pair DP twin bucket-identical 20/20; `verify_paper45` ALL PASSED; 47 pytest OK. Threaded into `count_ejlds`, `build_ejld_set`, `edge_triple_histogram`, `ejld_pair_hist._sweep` (both `old1` on reads1 and `old2[k] ≤ j` on consumer placement).
  - **Per-consumer window width becomes ≈ Tc/Tp + 2, BOUNDED — it no longer grows with HP.** That is the same physical quantity as RTAS's `Q_s ∈ {q, q+1}` and Becker's `b_i = ⌈(2Tp−Wp)/Tc⌉+1` ("two periods of overlap"), so a chunk of the long-standing "JLD space is inherently bigger than RTAS" gap was this artifact, not heterogeneous-vs-homogeneous. Harmonic raw JLD used to cross ABOVE RTAS at N=8 (1.58×) and N=11 (1.27×); with the floor it sits below at every N (0.59× / 0.35×). Non-harmonic still ~50 orders above RTAS (HP-explosion, orthogonal).
- **⛔⛔ THE HP-BOUNDARY CLAMP INVALIDATES EVERY "latency-safe" NUMBER UNDER `DA_SEMANTICS="sink"` (found 09-15, the user asked "为啥百分之百的gjld都safe 这不正常吧" and was right).** `DataEdge.p_oldest` ends in `return max(0, i)`: producer indices are clamped at 0, so a consumer job near t=0 is FORCED to read this hyperperiod's job 0 (release 0) instead of the previous hyperperiod's job that the register physically holds. Chasing that back along a chain pins every source near index 0, so under "sink" (`DA = d(sink) − r(source)`) **the computed age can never exceed hp** — and since a harmonic pool has `hp = max period ≤ Σ periods = L`, EVERY harmonic candidate comes out trivially latency-safe at α = 1, for every method. Measured with previous-HP (negative-index) reads allowed, the true max age exceeds L on 10/10 sample chains: (10,20,40) 40 → **100** vs L=70; (40,40,40) 40 → **200** vs L=120; (40,20,40,40,20) 40 → **300** vs L=160.
  - **This is not only a bound error — the candidate SPACE is wrong**: the "reads the previous HP's producer" candidates are never generated at all, so raw counts are understated too.
  - **Consequently DO NOT quote**: the "safe explodes 0.00075 → 0.49" result, the 71–94 % safe columns of the three-way comparison, the "Sec.5 propagated → 100 % safe" measurement, or any harmonic safe number at α = 1. What those tables actually measured is **each method's own composition slack against a degenerate ground truth of 100 %**. The α-sweep's safe column is only meaningful below `α* = hp / Σ periods` (≈ 0.53 for harmonic N=5 — which is exactly where that table's safe fraction starts falling).
  - The **prune** side and **dead-pair** numbers are far less affected (they do not depend on reaching back past t=0 the same way), and the closed-form finding that Sec-5's UB slack is exactly `Σ_junc (T − W)` was verified per chain and stands.
  - The old `"next"` semantics hides this: it extends the SINK across the boundary (`next sink = next-HP C_0`, `+hp`), which partly compensates. The SOURCE side is clamped in both.
  - **⚠ USER RULING 09-15: this is NOT a bug and must NOT be "fixed" by allowing previous-HP reads** ("不允许读上个hyperperiod的"). The model is ONE hyperperiod from t=0 with no history; the clamp is the model. Consequence, stated honestly: under this model + `"sink"` every candidate's age is `≤ hp` **by construction**, so the latency test is VACUOUS whenever `L ≥ hp`, i.e. for `α ≥ α* = hp / Σ periods`. Do not touch `p_oldest`.
  - **USER DECISION 09-15: harmonic cases are RETIRED; the only pool from now on is `NONHARM = [10, 30, 50, 100]`** (`jld_pruning_singlechain_jld.py`; was `[5,10,15,20,50]`; `HARM` left defined because everything imports it, but do not run it). Rationale: harmonic hp = max period ≤ ΣT always ⇒ always vacuous. **BUT the new pool only escapes the vacuous regime for SHORT chains** (`scratchpad/pool_check.py`, 2000 draws/N, hp ∈ {10..300}): fraction of chains with `hp > ΣT` (α=1 meaningful) = N=3 47 %, N=4 57 %, N=5 49 %, N=6 36 %, N=7 19 %, N=8 11 %, N≥9 ≤ 3 %, N≥11 0 % — hp is capped at 300 while ΣT ≈ 47.5·N. And the explicit-enumeration size guards (`SET_CAP=2000`, `PAIR_CAP=3e6`) reject exactly the hp=300-with-period-10 chains, so AMONG GUARD-ACCEPTED chains the meaningful fraction is N=3 43 %, N=4 45 %, N=5 16 %, N≥6 ≈ 0 %. ⇒ any α=1 safe-side experiment on this pool must (a) stay at N ≤ 5 or use α < hp/ΣT per chain, and (b) use the DP twins, not explicit enumeration, or it is measuring the vacuous regime again.
  - **USER DECISION 09-15 (not yet applied to code): `L = α · Σ(DISTINCT periods)` (the WATERS convention; max 190 on this pool, does not grow with N) and experiments go up to N = 7 only.** Every driver still uses `sum(per)`; switch them when the next experiment is written.
- **⚠ DATA-AGE SEMANTICS SWITCHED (`ejld_core.DA_SEMANTICS`, 09-14, user-directed "现在就把DA的定义改了吧"). DEFAULT IS NOW `"sink"`: `DA = f(C_j) − s(P_i)`** (source starts → the sink job that consumes its value finishes) instead of the legacy `"next"`: `DA = f(C_{j+1}) − s(P_i)` (Günzel's full MDA, which runs on to the NEXT sink because the output stays the effective one until recomputed).
  - **Why it matters — the junction term collapses from an interval to a point.** For chain `A_i→B_j→C_k`, `seg1 + seg2 = [whole chain] + [junction term]` with junction term `f(B_{j+1}) − s(B_j)` under "next" (spans TWO consecutive B jobs ⇒ only pinned to `[2W, 2T]` ⇒ the UB side subtracts 2W and the LB side 2T, and that asymmetry is what made LB pruning structurally dead) but `f(B_j) − s(B_j) = W_B` **EXACTLY** under "sink" — one job's own execution. Same constant both sides. Residual per-junction composition slack halves, `2(T−W) → (T−W)`; what remains is "max of a sum ≠ sum of maxima" (B_j cannot both start as early and finish as late as possible), which is precisely what the pair-level analysis removes. Worked anchor, chain (10,10,20) L=40, gjld B0←A0/B1←A1/C0←B1: true max 30 vs Sec5 48 (slack 18 = 2(T−W)) under "next"; true max 10 vs Sec5 19 (slack 9 = T−W) under "sink".
  - **VERIFIED AGAINST EVERY SCHEDULE, not just against the old code** (`scratchpad/verify_da_semantics.py`): exhaustive integer-grid enumeration of all schedules of small edges/pairs, true min/max DA per job chain vs the analytic (LB, UB). **Both semantics: 0 unsound, and 100% TIGHT** — 47 edge chains + 115 pair chains, every LB and UB actually attained by some schedule. Also: edge DP twin (`_edge_triple_histogram_sink`) bucket-identical to explicit enumeration 14/14 under both; `junc_span` returns `(Wc, Wc)` under "sink".
  - **Result on the enhanced main experiment (identical chains, α=1; `scratchpad/da_semantics_effect.py`): the SAFE side explodes, the PRUNE side does not move at all.** safe/raw harmonic N=5..12: 0.19→0.56, 0.04→0.54, 0.056→0.74, 0.0028→0.56, 0.094→0.40, 0.0075→0.61, 0.039→0.37, **0.00075→0.49 (650×)**; non-harmonic N=10: **6.3e-8 → 0.016 (2.5e5×)**, N=6 chains-with-safe 90%→100%. I.e. at N=12 harmonic roughly **half of the entire raw candidate space is now certified latency-safe at α=1**, versus 0.075% before. BUT possible/raw is unchanged to three significant figures in almost every row (71.0→71.0, 86.8→86.8, 64.8→64.8, …).
  - **⚠ That kills an earlier prediction of mine (recorded here so it is not repeated): I expected the LB/prune side to "revive" because the deduction drops from `2·Σ_junc T ≈ 2L` to `Σ_junc W ≈ N`. It does not.** The LB *evidence* shrinks by about the same amount — the large LB values came precisely from the next-sink coupling (the "42"), which "sink" removes. Net wash. All the pruning in the enhanced ladder is dead pairs, and dead pairs are DA-definition-independent.
  - **Cost (NOT settled — the user has not chosen):** "sink" breaks **MRT = MDA** (Günzel ECRTS'23 is proved for the full definition; reaction time then needs its own treatment), and it answers a different requirement — "the input was at most L old when the output was COMPUTED" vs AUTOSAR/Feiertag's "at any instant the currently-effective output rests on input at most L old". **If the chain's L is specified the AUTOSAR way, certifying under "sink" is NOT sound.**
  - **Ported:** `ejld_core` (`_chains_sink`, `junc_span`, `_edge_triple_histogram_sink`), `ejld_pair._pair_rows`, `paper45_core` (`pair_table`, `junc_table`, new `junc_consts`, eqs 14/17 — note **Sec 5 and Sec 5+junction become IDENTICAL under "sink"**, the per-job junction table has nothing left to sharpen). `paper45_core.DA_SEMANTICS` defaults to `"next"` (paper fidelity) and `verify_paper45.py` forces both modules to `"next"` + freshness `"off"`. **NOT ported: `ejld_pair_hist._sweep` (the pair histogram DP twin)** — it settles a chain one placement late and finalises a wrap chain, neither of which exists under "sink"; it raises `NotImplementedError` there, and `singlechain_enhanced_nh_noguard.py` + `gcl_enh_table.py` are pinned to `"next"` so their recorded runs stay reproducible. Porting `_sweep` is the open item.
  - **Effect on the enhanced main experiment (IDENTICAL chains — drawn with "off" so the size guard admits the same population; `scratchpad/freshness_effect.py`): raw gjld × 0.84→0.40 (harmonic) and × 0.53→0.12 (non-harmonic), shrinking MORE as N grows; possible/raw improves modestly (non-harm N=12 41.6%→32.4%), safe/raw improves 1.1–8× (non-harm N=12 3.1e-9→2.4e-8); chains-with-safe unchanged (100%).** Net at non-harm N=12: latency-possible candidates 3.0e13 → 2.9e12 (10×). NOTE these are the SIZE-GUARDED chains (small HP); the floor's big wins (10→10@300: 4000×) live in exactly the chains the guard rejects, so on the no-guard population the gain should be far larger, and some previous `StateExplosion` / `|set|>cap` chains may now be computable. Recorded tables in this file were produced WITHOUT the floor; re-run before quoting them together.
- **Per-ejld JUNCTION bounds (user's 08-04-night idea, implemented + verified): `EJLD.junc_span = (junc_lb, junc_ub)`.** The junction overlap `f(C_{q+1})−s(C_q)` is NOT free in `[2Wc, 2Tc]` — under an ejld the junction job can't start before its own producer finishes (`ES_q = max(r(C_q), r(P_reads[q])+Wp)`), so per-ejld: `junc_ub = max_q [d(C_{q+1})−ES_q] ≤ 2Tc`, `junc_lb = min_q [EF_{q+1}−(d(C_q)−Wc)] ≥ 2Wc` (wrap pair included). New tests `gjld_impossible_junc`/`gjld_certified_junc` subtract the CHOSEN upstream ejld's junc terms (non-last edges on the chain) instead of the generic constants. Soundness invariants asserted per-gjld across all probe runs: old-impossible ⊆ new-impossible, old-certified ⊆ new-certified, cert∩imp=∅ — all held. **Probe results (`singlechain/ejld_junction_probe.py`, brute-force small chains): certified side benefits most — first certifications appear at α=1.2 (W=1) and even α=1.0 (W=T//3, chains (10,20,40)/(5,10,20)) where the generic constants provably certify nothing; (10,15,20) W=1 α=1.5: certified 5→14. Impossible side gains small (a few extra prunes; evidence still capped ~HP).** Also: **WCET is a two-sided knob** — larger W raises LB evidence (impossible fires more, e.g. (5,10,15): T//2 prunes 24→11 raw-to-surviving) but shrinks feasibility windows so freshest reads get older (certified min ΣUB rises: 40→45→55 for W=1→T//3→T//2). `singlechain/ejld_junction_sweep.py` = α* grid + pool-wide aggregate. DP-twin support for junc_span NOT yet implemented (explicit sets only; small chains).
- **PAIR-level zero-slack analysis (user-directed, 08-04/05; `jld_pruning/ejld_pair.py` + `singlechain/ejld_pair_probe.py`): the breakthrough.** For adjacent edges the (p1,p2) pair pins every 3-job E-chain `A_i→B_j→C_k` concretely, so NO junction sandwich is needed: `pair_bounds` computes per-chain `DA_LB = EF(next sink; s=LS(A_i)) − LS(A_i)` (EF forward pass through the next sink's own stack AND its predecessor C, with source-coupling `s+Wa` wherever A_i appears, wrap via periodic shift; DA(s)=EF(s)−s non-increasing ⇒ evaluating at LS is sound) and `DA_UB = d(C_{k+1}) − r(A_i)`; PAIR_LB/UB = max over chains. **`pair_feasible` (ASAP pass) found a NEW prune class: DEAD pairs** — chained waits (C waits B waits A + same-task sequencing) miss a deadline even though every single read is pairwise feasible (12/150 at W=1); for feasible pairs LB≤UB guaranteed (assert). **Results on (5,10,15), α=1: generic and junction tests prune/certify 0/0; PAIR prunes 73 + 12 dead = 85/150 unusable and certifies 14 (undecided 150→51). Certified α* ladder: generic 1.27 → junction 1.07 → PAIR 1.0. Edge-set deletions at α=1 (user's goal): A-B 2/30, B-C 2/5 ejlds have NO usable partner → deleted; T//3: A-B 10/30, B-C 1/3. Zero inversions observed (decoupled junction test never over-claimed vs exact pair LB — loose but safe in these runs; its pivot-chain-not-in-image soundness concern remains theoretical).** Pair analysis = the "coarser segmentation" middle layer: prunes ejld-PAIRS before gjld enumeration (a dead/impossible pair kills every gjld containing it), and single ejlds via empty compatibility. For chains >3 tasks: pair covers adjacent 2-edge segments; full-gjld EST/LS trace is the zero-slack top layer (not yet built).
- **CONDITIONED Step-A via bottleneck DP (user's 08-05 idea, `singlechain/ejld_conditioned_probe.py`):** set-level ejld pruning with near-pair tightness and NO partner enumeration. Key structure: every E-chain's pair-LB depends on the partner ejld only through **two adjacent reads** (`reads[k], reads[k+1]`; wrap chain adds `reads[0]`), so `min over p2 of PAIR_LB(p1,p2) = ` a **min-max (bottleneck) path DP** over the partner's read positions (state = (position, current read, j0); cost = per-chain LB; LS relaxed to per-edge — no C-cascade — to keep 2-read locality; sound). p1 deletable iff DP-min ≥ L. Results at α=1 (deleted A-B ejlds, OLD / cond-DP / EXACT-pair): (5,10,15) W=1: 0/2/2 (matches exact); T//3: 0/8/10; (5,15,10): 0/3/6 and 0/4/6; (15,10,5): 0/1/1, 0/1/2. Remaining gap vs exact = relaxed LS + dead-pair info unused. Cost `O(|S1|·m·lat²)` vs exact's `O(|S1|·|S2|)` — this is the scalable form for huge non-harmonic sets. Also closes the old decoupled test's soundness concern (only junction jobs the partner actually reads are used). Asserts held: cond ⊆ exact, prefix-determinism.
- **Long-chain generalization + smoke test (`singlechain/singlechain_enhanced_smoke.py`):** edges grouped left-to-right into **2-edge segments** (odd tail = 1 edge); per segment the pair-level exact quantities (max/min chain LB, max UB; DEAD pairs removed) feed the extended-compositional two-sided tests at SEGMENT granularity with **junction-aware boundary constants** (junc_span of the left segment's last-edge ejld); counted exactly by segment-histogram convolution/DP (no gjld enumeration; brute-force verified on small chains; raw asserted == original framework). **Smoke results (N=2..8, one chain per N, α=1, where the ORIGINAL framework prunes nothing and certifies 0 everywhere):** harmonic N=8: dead-pair pruned 1.39e7/2.86e7 (~49%), surviving 1.47e7, certified 2.53e6; N=7: surviving 6.76e3→1.77e3 (−74%), cert 780; N=4/5: cert 12/24 and 4/4. Non-harmonic (size-guarded draws: explicit-set prototype needs enumerable edge sets, chains redrawn until caps fit): N=5: dead 66%, cert 6.9e4; N=8: dead 55%, cert 2.9e4. → figures `singlechain_enhanced_smoke{,_table}.png`. Remaining gap to close later: DP-twin for huge non-harmonic edge sets (pair space 1e22+), upstream-direction conditioned pruning, cross-segment pair (rolling/overlapping segments).
- **Main enhanced-framework experiment (`singlechain/singlechain_enhanced_n5_10.py`, user-specified): N=5..12 (extended from 5..10 on 08-05), 100 chains/N, geo-mean (floor-1), enhanced ladder ONLY** (segment pairs + dead pairs + junction-aware constants). **⚠ TERMINOLOGY FINAL (user-decided 08-05 after two rounds — survived/certified → possible/guaranteed → latency-undetermined/latency-safe → FINAL): `latency-possible` / `latency-safe`, with latency-possible ⊇ latency-safe (a SUPERSET, per user — not the disjoint residue).** **latency-possible** (green line) = cannot be proven to violate any chain latency bound (raw − dead pairs − LB ≥ L); the "latency-" prefix scopes the claim: NOT "feasible in reality" (besides truly-valid gjlds it can contain all-schedules-violate-DA-but-LB-too-loose ones and even ones with no deadline-feasible schedule — the user's own critique, kept in the footnotes); the non-safe rest needs schedule + exact DA check. **latency-safe** (red) = ∀S: deadline-feasible(g,S) ⇒ every chain DA bound met ("schedulable ⇒ latency OK"); does NOT assert schedulability (vacuous if S(g)=∅); safe ⊆ possible holds structurally (Σ(ub−jlb)<L forces Σ(minlb−jub)+maxΔ<L). Internal dict keys keep `surv_gjld`(=possible)/`cert_gjld`(=safe). **Table = raw ejld / raw gjld / latency-poss. ejld / latency-possible gjld / latency-safe gjld / possible÷raw% / safe÷raw% (two ratio columns per user; safe/raw formatted `{x*100:.2g}%` because it spans 21%→2e-8%)**; chains-w/-safe% console-only; both figures carry full-definition footnotes. **The JSON cache (`figures/singlechain_enhanced_n5_10_results.json`) stores PER-CHAIN values; `--replot` re-renders AND re-aggregates in seconds** (this rename was done as a pure replot). **Results at α=1 (100 reps): harmonic — safe > 0 for 100% of chains at every N=5..12, possible/raw falls 65%→31-34%, safe/raw falls 21%→0.08% (N=12: raw 2.0e8 → poss 6.8e7, safe 1.5e5, RTAS 1.6e10); non-harmonic (size-guarded) — safe >0 for 92-100% of chains, possible/raw 70%→50%, safe/raw 0.9%→2e-8%, possible crosses above RTAS from N≈7-8 (HP effect; N=12: poss 1.4e14 vs RTAS ~1.3e12); ejld sets shrink only ~4-10%. Safe geo-mean noisy across N (tracks per-chain slack).** Figures `singlechain_enhanced_n5_10{,_table}.png` (figure = RTAS / latency-possible / latency-safe; filename keeps the historical n5_10 name). NOTE: `singlechain_enhanced_harm80.py` still uses the old surviving/certified labels — sync if rerun.
- **Harmonic-pool sensitivity (`singlechain/singlechain_enhanced_harm80.py`, 08-05): adding 80 to the harmonic pool (HP doubles for chains containing it, alignment preserved) does NOT hurt certifiability — cert>0 stays 100% at every N=5..10.** This splits the two causes of "harmonic looks good": (a) cert% = ALIGNMENT (every job same phase ⇒ max-over-jobs UB stays at its typical ≈Tp+Tc; robust to HP stretching); (b) the count gap below RTAS = SMALL-HP effect, but adding 80 keeps the gap roughly unchanged (RTAS/surv 27–353× → 30–438×, mixed by N) because RTAS pays ~q² for the new large-ratio edges (5→80: 153/edge) while JLD job counts only double. Caveat: size-guard rejections (33–143 per 100 accepted; w/80 66–81% vs unbiased 67–89%) clip precisely the JLD-heaviest chains (a 5→5 edge at hp=80 has ~3.5e7 ejlds > SET_CAP), so unbiased JLD growth is understated. Figures `singlechain_enhanced_harm80{,_table}.png`.
- **⚠ PAIR-LEVEL HISTOGRAM DP TWIN (`jld_pruning/ejld_pair_hist.py`, built 08-05 on user's "用直方图试试" — closes the main open item):** computes a 2-edge segment's two histograms (`h_sur[(PAIR_minLB−junc_ub, PAIR_maxLB−PAIR_minLB)]`, `h_cer[PAIR_maxUB−junc_lb]`, dead pairs excluded) over the FULL pair space without enumerating it. Sweep over B jobs (choose reads1[j], non-decreasing + ASAP-B deadline check) interleaved with C-consumer placements (reads2[k]=j blocks, ASAP-C check ⇒ dead pairs die in-DP); chain k settles at placement k+1 (settle-one-late), wrap chain at finalize via (j0,i0) anchors; ls_A(a) resolved at the first C read of a's first B reader or that block's close; junc accumulates in-sweep. TWO separate sweeps (mode="sur"/"cer" — downstream convolutions never join the histograms, so splitting is exact and keeps states small; cert mode needs no ls/s machinery at all). States merge on identical tuples; after k==mC, sa/fC normalized to 0 to merge further. **Verified bucket-identical to explicit enumeration on a 68-case battery** (dead pairs up to 61%, an all-dead case, wrap couplings, shared producers, skipped/multi-read B jobs, hp=1..3× local lcm, W=T//3). **Scale: handles pair spaces up to ~6.7e18 (10→20→15@hp300, 147 s; 2.5e12 in 2.3 s); remaining failure mode = StateExplosion (>3e6 states, `MAX_STATES`), seen for some X→Y→50@hp300 shapes in sur mode (15→20→50, 10→15→50) — future work: further state reduction.** The no-guard script now routes: explicit ≤6e4 pairs → else pair DP → tail edges beyond 2e5 use `edge_triple_histogram`; only StateExplosion chains report not-computable.
- **No-guard unbiased non-harmonic run (`singlechain/singlechain_enhanced_nh_noguard.py`, user-requested 08-05): pool [10,15,20,50] (5 dropped), N=5..12, 5 UNBIASED draws/N — no redraws; chains the explicit prototype cannot enumerate (edge set > 2e5 or segment pair space > 3e6) are REPORTED as "not computable" with the offending edge, never replaced.** Truly guard-free ENUMERATION is impossible: hp=300 (whenever {15,20,50} all appear, ~91% of draws at N=12) gives 10→15 ≈ 3.7e12, 10→10 ≈ 3.8e15 ejlds (brute force 5 years – 1e16 years per failing segment at ~3e4 pairs/s). **Pre-DP run: only 8/40 chains computable. WITH the pair DP twin (same 40 chains): 27/40 computable (N=5: 5/5, 6: 4/5, 7: 3/5, 8: 4/5, 9: 2/5, 10: 3/5, 11: 2/5, 12: 4/5) — e.g. the raw 8.7e99 N=11 chain now computes exactly (poss 9.6e98, safe 2.8e17); run ~50 min.** All 13 remaining failures = sur-mode StateExplosion on small-period-adjacent @hp=300 segments (10→15→20, 10→10→15, X→Y→50 family). **Unbiased findings: possible/raw is much LOWER than the size-guarded sample suggested — 14-58% at most N (N=12: 13.7%, N=11: 18.4%; guarded said 50-75%) ⇒ the pruning bites harder on the big chains the guard used to hide; safe>0 on 24/27 computable chains even at α=1, with safe counts up to 1.3e31, though safe/raw collapses to ~1e-52..1e-58% at large N.** Table quirk: comp-subset geo-means can exceed the all-draws geo-mean (different chain subsets — not a bug). Segments stream/DP into histograms (flat memory; explosions cached); per-chain JSON + `--replot`; figure x-labels carry k/5. Figures `singlechain_enhanced_nh_noguard{,_table}.png`. Next lever: transfer-matrix state factorization over quiet B runs (then numpy/GPU vectorization — user asked; plan: factorize → numpy → CuPy, states 3e6 → ~1e9, counts need uint128 or float64-with-documented-error).
- Compute-only for now; network-job expansion (slides 10–12: remote edge C←P expands through per-hop network jobs, reusing the FIRST reader's network jobs for repeat reads) is designed but not implemented.
- `count_singlechain` counts (total/surviving/certified) by DP without enumerating gjlds; `build_ejld_set` is explicit-enumeration with a cap. **`edge_triple_histogram` is the DP twin** for huge edges (state = last producer, group LS, running maxUB/maxLB/minLB; 5→10 hp=300 with 3.2e22 ejlds → 146 buckets in 0.86 s) + `prune_edge_hists` / `count_singlechain_hist`. **Triple-verified**: 99 edges DP≡explicit bucket-wise; 42 (chain,α) cases hist-DP ≡ explicit-DP ≡ brute-force per-gjld classification — 0 mismatches. Small-example anchors: 20→20 hp=40 both-read-P0 → (UB,maxLB,minLB)=(60,23,3); 20→30 hp=60 → 5 feasible ejlds (raw 6).
- **Experiment `singlechain/singlechain_ejld.py`** (→ `figures/singlechain_ejld.png` + `_table.png`): N-sweep, both pools, `L=α·Σperiods`, α=1 (user: keep this convention). **Findings: at α=1 BOTH two-sided tests are nearly inert for single chains** — certified = 0 structurally (freshest per-edge `DA_max^UB = Tp+Tc` exactly; Σ over edges exceeds L by exactly `Σ_junc(T_k−2W)`), and the impossibility test needs evidence > `L + 2ΣT_junction`. **Certified turns on in α ∈ (1.2, 2.0): 100% of chains certifiable at α=2.0; threshold `α* = 1 + Σ_junc(T−2W)/ΣT → 2` as N grows; harmonic ≈ non-harmonic on the certified side.**
- **⚠ FINAL VERDICT (2026-08-04, user agreed and stopped the experiment): per-edge impossibility pruning is STRUCTURALLY DEAD.** The LB-side junction slack `2·Σ_junc T ≈ 2·Σperiods` is a constant that does NOT scale with α, while the max provable age of any ejld is ~HP (wrap chain ≈ HP+2W after the "42" fix). Whenever `HP < 2·Σperiods` (always for harmonic since HP=max period; for non-harmonic once N≳5) the test can never fire — for ANY α, no matter how stale the ejld. Only exception: very short heavily-non-harmonic chains (N≤4, HP≫ΣT). This is an honest negative result with a clear cause: **per-edge decomposition maximizes junction count ⇒ maximal slack**. The identified fix (not yet built): **coarser segmentation** — e.g. 2-edge segments halve the junctions/slack but need joint DA bounds per ejld-PAIR; granularity is a tightness-vs-cost knob (1 segment = exact per-candidate analysis, per-edge = cheapest/loosest). The certified (UB) side is NOT affected by this disease (its constant is only 2WCET/junction); its only issue is α=1 tightness. The α=1 singlechain_ejld experiment was stopped mid-run as meaningless; figures on disk may be stale/partial.

### Fixed-GCL network pruning (08-25, user-directed — KEEP IT SIMPLE)
User's hypothesis: every edge's PCP→queue (q3|q4 per link) is GIVEN and every port's GCL is FIXED; a gjld induces flows; prune the gjld if some flow cannot reach its consumer in time. After a false start (I had pushed network delay into the DA LB/LS formulas — user: "完全乱了"; reverted, `ejld_core`/`ejld_pair` untouched except `pair_feasible` now tolerating negative producer indices), the user pinned the SIMPLEST sound test: **`singlechain/gcl_solo_prune.py`** — ONE fixed 5-task chain `[10,20,10,20,40]` on `RS,S1,S2,RS,S1` (topo = `jld_pruning/topo.txt`: ring sw00-sw01-sw03-sw02, S1/S2 on sw00, RS on sw03; routes given manually in `gcl_net.py`: S1↔S2 via sw00, S1↔RS via sw01, S2↔RS via sw02), queues q3,q4,q3,q4, GCL per port TG=5 with random offset o, q3 `[o,o+1)`, q4 `[o+2,o+3)`, frame 1. **Best-case test per remote dependency C_j←P_i: ready=r(P_i)+W, per hop take the earliest window ≥ ready, arrival > d(C_j)−W ⇒ gjld definitely unschedulable (sound: all best-case; passing ≠ schedulable).** `gcl_net.py` also holds a per-link EDF slot-matching check and a constructive greedy (both brute-force verified) — NOT used by the simple script. **Result (300 GCL draws, raw 294 gjlds): mean 78% of gjlds pruned (modes 57% / 82%), 34/300 draws prune everything; killed ejlds sit on the 4-hop 10→20 edges (fresh read P_1 has 8 slack vs 4-hop min delay 4–20), never on 20→40.** **Combined with enhanced on the same 294 gjlds (α=1): enhanced alone prunes 47.6% (154 possible, 37 safe); enhanced+GCL 80.5% — but 95% of enhanced's prunes are ALSO GCL-pruned (enhanced adds only 2.1% of raw on top of GCL; GCL's 78% is so broad it swallows everything). `singlechain/gcl_solo_sweep.py` sweeps α∈{1,.9,.8,.7} × GCL (TG,window) × placement: enhanced is α-INSENSITIVE here (47.6% → 49.7% at 0.7; dead-pair dominated); complementarity is set by the GCL width: best = 4/2/4/4 hops with TG5 / 2-ms windows (q3 [o,o+2), q4 [o+2,o+4)): enh 47.6%, GCL 51.0%, union 67.2% (enh-only 16.2%, GCL-only 19.6%, overlap 31.4%, no all-pruned draws); TG3/w1 similar (union 61.1%). TG2 or 2-hop-only placements ⇒ GCL prunes 0; TG5/w1 with all-4-hop ⇒ GCL prunes 98% (179/200 draws prune everything — boundary artifact).** **`singlechain/gcl_enh_table.py` (N=3..8 table, user-requested): 20 random chains/N × 3 GCL draws, TG5/window 2, random placement+queues, pools harmonic [10,20,40] / non-harm [10,15,20], α=1, exact ≤2e4 gjlds else 5000 samples. Pruned fraction of raw (GCL / enhanced / both): harmonic N=3 9/11/20%, N=4 32/9/36, N=5 19/26/35, N=6 43/9/50, N=7 47/21/55, N=8 60/25/71; non-harm N=3 25/25/45, N=4 42/5/45, N=5 66/20/69, N=6 60/22/67, N=7 74/19/76, N=8 84/24/84. GCL grows with N (more remote 4-hop edges per chain), enhanced stays ~10-25% on these pools (no period-5 ⇒ few dead pairs), overlap grows with N so 'both' ≈ GCL at large N. → now `figures/gcl_enh_table_1.png`. The script's default run is a SWEEP (7 GCL (TG,window) × 3 placements {random, S1/S2 alternate=all 2-hop, S1/RS alternate=all 4-hop} × α∈{1,0.8}, 8 chains/N) ranked by mean-over-N union gain = both − max(gcl,enh); log `figures/gcl_enh_table_sweep.log`. Ranking: #1 TG5/w2 random α=1 (gain 9.0%, both 52.6%), #2 TG3/w1 random α=0.8 (7.9%, 52.2%); all-4-hop placements prune 87-89% by GCL alone (gain ≈1-2%), all-2-hop or TG2 give GCL ≈0-25%. Table #2 (TG3/w1, α=0.8, → `gcl_enh_table_2.png`; note its chains differ slightly from #1 because rng consumption differs with TG): harmonic gcl/enh/both N=3 27/6/31, N=6 39/28/54, N=7 61/37/73, N=8 32/24/49; non-harm N=3 49/51/72, N=5 47/22/55, N=8 72/30/77. Gains are modest everywhere (≤ ~20 points) — the two tests overlap increasingly with N.** **`singlechain/gcl_only_table.py` (user's "先把单用 GCL 剪的做成表"): GCL test ALONE, N=3..8, columns TG5/w1, TG5/w2, TG4/w1, TG3/w1, random placement/queues, 20 chains/N × 3 draws — the placement/queue/offset rng is now a per-chain stream (`run_config`: `arng = Random(f"{SEED}-{pool}-{n}-{k}")`) so every column sees IDENTICAL chains (the earlier gcl_enh_table_1/2 figures predate this and had slightly different chains per config). Pruned: harmonic N=3..8 TG5/w1 43/35/44/46/57/83%, TG5/w2 30/27/27/35/31/54%, TG3/w1 26/17/27/30/24/45%; non-harm TG5/w1 53/65/80/88/83/94%, TG5/w2 37/54/57/68/67/79%, TG3/w1 35/49/52/61/66/79%. → `figures/gcl_only_table.png`.** Caveats: (1) HP-start boundary — consumers near t=0 have no previous-HP producer to fall back on (compute-only never hit this since W=1 always fit), so some "all pruned" draws are a t=0 artifact, fix = allow previous-HP (negative-index) reads; (2) period-5 consumers can never take a 4-hop route (slack 3 < 4 hops) — chains with 5 as a remote consumer die wholesale under this GCL model.

### Layout (PRUNED 2026-09-14 on the user's "该删的删该留的留,只保留最核心的算法")
```
jld_pruning/
  ejld_core.py         # THE framework: ejld sets (+freshness floor), DA triples,
                       #   junction bounds, gjld tests, edge histogram DP twin
  ejld_pair.py         # pair-level EXACT bounds + dead pairs  (the tightest test)
  ejld_pair_hist.py    # pair histogram DP twin (full pair space, no enumeration)
  ejld_conditioned.py  # set-level deletion via bottleneck DP (was singlechain/..._probe.py)
  gcl_net.py, topo.txt # fixed-GCL network model; arrival/next_start now live HERE
  jld_pruning_core.py  # RTAS'20 baseline count + the superseded MDA histogram engine
  singlechain/         # 5 experiment drivers (enhanced main, no-guard, JLD-vs-RTAS, 2x GCL)
  paper45/             # clean-room impl of the PAPER's Sections 3-5 + verify + sec4j/sec5j
                       #   + compare_multichain_short (the only multi-chain driver left)
```
**Deleted 09-14** (all findings already recorded in this file; tracked ones are
restorable from git history, the untracked ones are gone):
`legacy/`, `multichain/`, `SIMULATION_RESULTS.{md,txt}`,
`singlechain/jld_pruning_singlechain_jld_{alpha,bestcase,combined,homogeneous}.py`,
`singlechain/singlechain_ejld{,_smoke}.py`, `singlechain_enhanced_smoke.py`,
`singlechain_enhanced_harm80.py` (also had the stale surviving/certified labels),
`singlechain/ejld_{junction_probe,junction_sweep,pair_probe}.py`, and their figures
— plus UNTRACKED and therefore unrecoverable: `singlechain/gcl_solo_{prune,sweep}.py`
(its `arrival`/`next_start` were moved into `gcl_net.py` first, since
`gcl_enh_table.py` imports them) and `paper45/compare_sec4_sec5.py` (the 4-variant
figure the user called unreadable; superseded by `sec4j`/`sec5j`).
Post-cleanup checks: 47 pytest OK, `verify_paper45` ALL PASSED, `ejld_core` and
`ejld_pair_hist` self-tests OK (72/72 pair cases bucket-identical, 547,714 live pairs).

### `paper45/` — paper Sections 3–5 clean-room implementation (08-18, user-requested)
Implements the paper draft ("Compute–Network Co-Scheduling for Data-Age-Constrained DAG Applications", 08-18) EXACTLY by its equation numbers, independently of `ejld_core`: `paper45_core.py` (eq 3 LS, eq 5 DA_UB, eqs 6–8 DA_LB incl. periodic wrap `pred(m_j+1)=pred(1)+m_i`; Sec-4 U eq 9 / B eq 10 with the last-edge-pivot contrib; Step A eq 11 fixpoint; Sec-5 job-correspondence table recursions eqs 13–18; `sweep_chain` DFS enumerates a chain's full gjld space classifying under both sections, asserting Theorem 6 `B ≤ B̂ ≤ Û ≤ U` per gjld). `verify_paper45.py` ALL PASSED: paper 3.1 anchors (60,42,3)/(40,4,4); **cross-check vs ejld_core: 20 edges / 196 edge JLDs — sets and per-consumer (UB,LB) rows identical** (note: paper usability is NON-strict ≤, ejld_core strict <; battery restricted to multiples-of-5 pools + W=1 where they can't differ); Step-A soundness brute-forced; report: Sec-5 still leaves LB +15~25 / UB +18~38 slack vs the exact pair bounds (the generic 2W/2T junction constants — quantifies paper 5.5's own caveat). **`compare_sec4_sec5.py` (extended 08-18 to FOUR variants on user's "junction 都改成 enhanced 试试": S4/S4j/S5/S5j, where S4j = summaries + per-edge-JLD junc_span aggregate, S5j = correspondence + PER-JOB junction bounds (`junc_table` — only correspondence can use per-job values; asserted per-gjld: U5j ≤ {U5,U4j} ≤ U4, B5j ≥ {B5,B4j} ≥ B4). Findings (30 chains/N, N=3..8 → `figures/compare_sec4_sec5{,_table}.png`): (1) generic-constants Sec5 never moves the certification frontier (first-safe α* == Sec4's every cell, ≈1.30→1.68); (2) the junction upgrade is what moves it: α*safe drops to ~1.16→1.41 (S4j) and ~1.12→1.40 (S5j) — per-job on top of aggregate adds only −0.01..−0.05 on the frontier, BUT above it S5j certifies 20-120× more gjlds than S5 (safe@α=1.5 harmonic N=6: 8.83→195, N=8: 1.38→92.8; non-harm N=8: 1.12→166); (3) prune side: S5j is strictly strongest and correspondence+per-job COMPOUND (harmonic N=6 α*prune: S4 −0.45 / S5 −0.11 / S4j −0.18 / S5j +0.14; S5 vs S4j are incomparable, order flips by cell); still ~no pruning at α=1 for N≥5. (4) α=1 certification stays 0 for ALL four — S5j still leaves LB +14~20 / UB +16~34 slack vs the exact pair bounds (verify report): per-job junc uses only "junction job waits for its own producer", while pair analysis has zero junction slack inside a segment (EF/LS propagation) + dead pairs. Ordering: S4 < {S5, S4j} < S5j < enhanced pair ladder. Next tightening if pursued: put pair-conditioned entries into the Sec5 recursion (= rolling segments). **Figures redone 08-18 in the enhanced-experiment style per user (the α* threshold plots were unreadable): log-count panels — black raw gjld + 4 red latency-safe lines (light→dark = S4→S4j→S5→S5j) at α=1.5 (α=1 certifies 0 for all four — stated in footnotes); table = raw / 4 safe columns / safe÷raw S4→S5j / pruned@α=1.** NOTE: paper45 draws are capped at ∏|edge sets| ≤ GJLD_CAP=5e4 (explicit per-gjld enumeration — Sec5's recursion has no counting DP twin; the paper itself doesn't claim one, 5.5) so raw magnitudes are NOT comparable to the enhanced tables' (different guard, different chain population); only within-table comparisons are meaningful.
- **`sec4j_singlechain.py` (08-18, user's "先只做 Section 4 + junction,和 enhanced 一样的实验" — the 4-variant tables were too busy): Section 4 with junction-aware constants ONLY, on the IDENTICAL chains of `singlechain_enhanced_n5_10.py` (imports its `draw_chain`/NS/REPS/SET_CAP, same seed ⇒ same draws — raw gjld matches the enhanced table cell by cell), same α=1 convention and same figure/table format (RTAS / latency-possible / latency-safe; N / raw / possible / safe / possible÷raw / safe÷raw). Counts are exact per-edge histogram CONVOLUTIONS (U4j/B4j are sums of per-edge terms), no gjld enumeration. JSON cache + `--replot`. **Result: at α=1 Sec4+junction classifies NOTHING on these chains — possible/raw = 100% and safe = 0 at every N=5..12 in BOTH pools (0% of chains pruned, 0% with a safe gjld) — versus the enhanced framework on the same chains: possible/raw 65%→31% and safe>0 for 100% of chains. This is the cleanest side-by-side of "summaries + junction constants" vs "pair-level exact segments".** Display fix: safe/raw is forced to 0 when no chain has a safe gjld (the floor-to-1 geo-mean would otherwise fake a tiny percentage — note the enhanced script has the same latent quirk, harmless there since safe>0). Figures `paper45/figures/sec4j_singlechain{,_table}.png`.
- **`sec5j_singlechain.py` (08-18, user's "Section 5 + junction,和 enhanced 一模一样的实验"): Section 5 with PER-JOB junction bounds on the identical enhanced chains, same format. Section 5 is per-gjld (no convolution shortcut), so chains with raw ≤ EXACT_CAP=2e6 are enumerated exactly (prefix-sharing DFS) and larger ones estimated by 20,000 uniform samples (each edge JLD uniform ⇒ uniform over the product); rows with estimates carry ≈ and an "exact k/n" column (harmonic 3-10/10 exact; non-harm 0-8/10). Runs in ~8 min (per-gjld cost is O(Σm) table lookups; edge data lru-cached by (Tp,Tc,H)). **Result: identical to Sec4+junction — at α=1 it classifies NOTHING on these chains (possible/raw 100%, safe 0 in every row of both pools; one non-harm N=6 chain pruned a negligible sliver), versus the enhanced framework's 65→31% possible/raw and 100% chains with safe on the same chains.** So on long single chains the whole summary/correspondence family (S4, S4j, S5, S5j) is inert at α=1; only the pair-level segments break through. Figures `paper45/figures/sec5j_singlechain{,_table}.png`.
- **`compare_multichain_short.py` (08-18, user's "很多条 3-4-task 短链" question): layered shared-task DAGs (fan3 1-3-1 / grid3 2-2-2 / fan4 1-2-2-1 / grid4 2-2-2-2; chains = ALL paths, 3-16 chains × 3-4 tasks; gjld safe = AND over chains, pruned = OR; L_c = α·Σper_c). Findings: (1) 3-task configs give the FIRST real α=1 pruning, and CORRESPONDENCE (not junction) drives it — fan3 harmonic pruned@1: S4/S4j 0/0 vs S5/S5j 2.43/2.43; non-harm grid3: 1.27→3.12 (junction upgrade adds ~nothing to prune on 1-junction chains; complementary to the long-chain finding where junction dominates cert). (2) Cert: fan3 safe@1.25 S4 1.97→S5j 6.99 (3.5×), safe@1.5 30→76; 4-task configs only junction variants certify at 1.25. (3) AND-over-chains cost: α*safe rises with #chains (S5j: fan3 1.22 → grid4 1.47); grid4@1.25 harmonic certifies 0. (4) α=1 certification still 0 everywhere (α*safe ≥ 1.19) — pair level remains necessary for safe@α=1. Prune thresholds S5j ≈ 0.70-0.75 on 3-task configs (S4: 0.37-0.48). Figures `compare_multichain_short{,_table}.png`. SHORT-CHAIN VERDICT: many-short-chain DAGs are Sec5's best regime (usable α=1 pruning via OR-over-chains + tiny junction slack), but the safe side still needs the pair framework.**
Each subdir script adds the parent dir (`jld_pruning/`) to `sys.path` so `import jld_pruning_core` works.

**⚠ Script paths in the narrative ABOVE are historical.** Many of those scripts were
deleted in the 09-14 cleanup (see the Layout section's Deleted list); the findings
they produced stand and are recorded here, but do not expect the file to exist. The
inventory below is the CURRENT one.

### Files (current, after the 09-14 cleanup)
**Algorithms (top level)**
- `ejld_core.py` — the framework: ejld sets (order-preserving + timing feasibility + local-edge freshness floor), the three per-ejld DA quantities, per-ejld junction bounds, the graph-level impossible/certified tests, and `edge_triple_histogram` (DP twin, no enumeration).
- `ejld_pair.py` — pair-level EXACT bounds (`pair_bounds`, `pair_chain_bounds`) + `pair_feasible` (dead pairs). The tightest test in the repo.
- `ejld_pair_hist.py` — pair histogram DP twin over the full pair space; self-test = 72 cases bucket-identical to explicit enumeration.
- `ejld_conditioned.py` — set-level ejld deletion via bottleneck (min-max) DP, no partner enumeration. (Was `singlechain/ejld_conditioned_probe.py`; it is an algorithm, not a probe.)
- `gcl_net.py` + `topo.txt` — fixed-GCL network model, routes, `Port`, flow checks, and the best-case `next_start`/`arrival` pair (moved here from the deleted `gcl_solo_sweep.py`).
- `jld_pruning_core.py` — `rtas_arrangement_count()` (the **faithful** RTAS count, eqs 11–16) plus the older MDĀ histogram/budget engine that the EJLD framework superseded. **Was named `jld_pruning_scaling.py`.**

**Experiments**
- `singlechain/singlechain_enhanced_n5_10.py` — THE main enhanced experiment (N=5..12, both pools, α=1; JSON cache + `--replot`).
- `singlechain/singlechain_enhanced_nh_noguard.py` — the unbiased no-guard non-harmonic run (pair DP twin; reports uncomputable chains).
- `singlechain/jld_pruning_singlechain_jld.py` — JLD-vs-RTAS baseline figure; also owns the shared `HARM` / `NONHARM` / `SEED` (imported by nearly everything, so do not delete).
- `singlechain/gcl_enh_table.py` — GCL vs enhanced vs both, N=3..8 + the config/placement sweep.
- `singlechain/gcl_only_table.py` — GCL alone across GCL configs on identical chains (the per-chain rng fix lives here).
- `paper45/` — `paper45_core.py` (the paper's Sections 3–5 by equation number), `verify_paper45.py` (the trust anchor), `sec4j_singlechain.py` / `sec5j_singlechain.py` (head-to-head with the enhanced experiment on identical chains), `compare_multichain_short.py` (the only multi-chain driver left).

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

## `jld_pruning/cosynth/` — exact JLD + schedule co-synthesis (09-15, fresh-eyes method — in scope)

The user asked (09-15): "forget my method; starting from ejld→gjld, how would YOU get a gjld that
meets latency AND is schedulable (compute + TSN, fixed GCL)? Explore until it is paper-grade."
Answer = `jld_pruning/cosynth/` (own README with model, theory notes, all numbers). **Requires
`ortools` (pip-installed 09-15).** Do not confuse with the counting framework: this one PRODUCES a
gjld + full time-triggered schedule, never enumerates.

- **Model (`cosynth.py`, CP-SAT):** one integer var `sigma[e][l]` per consumer job (domain = analytic
  window, order-preserving); job starts with NoOverlap per CU; unit frames per remote producer job
  with hop start `o+q_off+n·TG+ofs` inside the fixed GCL window, store-and-forward, NoOverlap per
  link **mod hp**; precedence `s ≥ avail[sigma]` (element); implicit comm `s ≤ avail[sigma+1]`
  (not-yet-overwritten, = "loose" freshness) or buffered (A6); DA per chain via **source-start
  propagation** (`da_encoding="propagate"`, default; `"index"` = nested index elements, same
  optimum, ~1.5× slower); objectives none / `min_maxda` / `min_slack`. `verify()` re-checks
  every solution independently. **Periodic steady state by default (`wrap_reads=True`: reads may
  reach the previous HP, index −1,−2,… = job k+n shifted −hp).** `wrap_reads=False` = the counting
  model (one-shot, clamp 0) — kept for apples-to-apples only. `capacity_cuts` = per-(link,queue)
  #frames ≤ slots/HP (precheck under send=all, cardinality under send=read).
- **Findings (all verified, see README §4):**
  1. Exact solve is cheap at the counting experiments' scale: single chains N=3..12, hp≤300,
     10^45 raw gjlds → feasible gjld+schedule in ≤18 s, optimum DA* proved in ≤67 s, 100 % of
     chains feasible at α=1 (L=Σ distinct periods) for N≥4; mean DA*/L ≈ 0.3–0.65.
  2. **⚠ ANY-PIVOT LOWER BOUND IS UNSOUND.** `gjld_impossible`, `count_singlechain`,
     `count_singlechain_hist`, the enhanced `surv` DP and `paper45` Sec-4 LB all take the pivot
     segment from any position; an interior pivot chain can be skipped downstream (consumer job
     not in the image of the sink's backward chains). Counterexample `[100,100,10,50]`
     (S1,S1,S1,S2): LB 85 vs true optimum 44; 617/1702 schedulable gjlds over-bounded in the
     [10,20,30] ground truth. **Last-segment pivot: 0 violations.** The "latency-possible" counts
     recorded above are therefore UNDER-counts (they prune realizable gjlds) — fix before quoting.
  3. Dead pairs and the GCL solo test are sound and (dead pairs) exact vs ground truth.
  4. The one-shot model (no history) makes 17/48 random chains and whole small instances
     infeasible purely from the t=0 artifact; the periodic model solves all of them.
  5. Freshest gjld minimises every UB term ⇒ latency-safe set non-empty iff the freshest gjld is
     safe (O(1) check). The safe threshold sits at α≈0.66→1.9 (N=3→8) while DA* stays 0.2–0.6.
  6. Constructive baselines (Layer-1 data-aware EDF + greedy GCL, rules latest-release /
     freshest / induced) meet α=1 on 0/10 chains from N=8 while exact meets 10/10; induced-JLD
     EDF is always deadline-feasible but its DA is 3–4.5× DA*.
  7. DAG scale (`exp_scalable_br.json`, layered DAGs up to 30 tasks / 400 jobs / 60 chains,
     util ≤ 0.68, buffered/read frames, propagate encoding): monolithic CP-SAT DECIDES every
     instance (13 feasible+verified, 5 proved infeasible) in ≤ 37 s; warm start (induced-EDF
     hint), GCL domain pruning and a two-phase relaxed-network→fix-σ decomposition bring NO gain
     (`scalable.py`). The earlier "hard" cases (index encoding, send=all) were **link
     over-capacity** (e.g. 126 frames > 120 slots on sw03→RS q4) which NoOverlap-mod-hp cannot
     prove — the capacity precheck proves it instantly. This is the analytic layer's real job:
     sound necessary conditions the solver cannot derive, not candidate counting. DAG
     `min_slack` OPTIMISATION does leave gaps at 120 s from ~16 tasks (frontier harder than
     feasibility).
- **⛔ PROBLEM SEMANTICS AS THE USER DEFINED THEM (09-16, corrects my model — read before touching
  cosynth/dacalc):**
  1. **Remote edge flows are JLD-DESIGNATED, not per producer job.** Only a producer job that some
     consumer reads produces a flow, ONE frame shared by all its readers: `p1→c1, p1→c2, p3→c3` =
     two flows, p2 sends nothing. Link load is therefore a function of the gjld, and a remote
     consumer simply reads its designated flow (no "overwritten by the next frame" constraint on
     remote edges). My `send="all"` + remote overwrite modelling was WRONG for this problem.
     `cosynth.py` now defaults to `send="read"` and applies the register-overwrite constraint to
     LOCAL edges only; `heuristic.py` transmits only designated producers (patched 09-16).
     **⚠ 09-28 USER RULING REVERSES THIS FOR THE NETWORK-METHOD LINE: the network task of a remote
     edge is a PERIODIC task with the producer's period, EVERY producer job sends one frame (job N_k
     carries A_k's data, fixed 1:1 dependency A_k → N_k), the chain is A → N → B and the JLD choice is
     "B_l after N_k". Link load is then JLD-independent (capacity = GCL precheck). Also: do not use the
     word "floor" with the user; say "B_l after A_k" (= B_l uses data of A_k or a later job). See
     `jld_pruning/cosynth/NETWORK_THEORY.md` §1, §10 and `NETWORK_METHOD.md`.**
  2. **Compute side: free start times, anything finishing by the deadline is fine** (offline table,
     not EDF) — my CP model is the right setting for this; CU contention may be analysed.
  3. **No reads of the previous hyperperiod** (one HP from t=0, no history); a consumer whose
     window is empty reads the initial value and carries no chain / no age. NOT YET applied to
     the code defaults: `Options.wrap_reads` is still `True` and an empty window still marks the
     model infeasible. The prepared patch (`wrap_reads=False` default, `sigma=None` = reads
     nothing, `dacalc` skipping such reads) is in the session scratchpad
     `patch_semantics.py`; the user stopped me before applying/re-running.
  4. Local edge = shared register: consumer reads the value present at its start, overwritten at
     the next producer's finish. **09-21 USER RULING: at a tie the NEW value is kept** (Becker's
     strict rule; supersedes the 09-16 "tie keeps the old value"), so the freshness floor is
     STRICT: P_k readable by C_l iff `l*Tc < (k+2)*Tp` (`FRESHNESS_POLICY="strict"`; the loose
     default of `ejld_core` still keeps the tie -- switch it for the antichain work; older
     recorded numbers used loose). Window `[p_oldest, p_latest] ∩ [0, n_p)`.
  5. **09-21 USER DECISION: FLOOR SEMANTICS.** A JLD read is a freshness LOWER BOUND (consumer
     starts after the designated producer finished; reading a fresher value by accident is
     fine). No "not yet overwritten" constraint. `cosynth`/`dacalc` `comm="buffered"` is this
     semantics; the `comm="implicit"` default was NOT switched (recorded experiments depend on it).
  6. **09-21 PROCESS RULING: "你先搞理论再弄代码"** -- settle the theory (ANTICHAIN.md) before
     touching code; do not launch reruns on a modelling change before the write-up reflects it.
  ⇒ Every cosynth/theory number recorded below was produced under `send=all` + periodic wrap +
  remote overwrite and must be re-run under these semantics before being quoted.
- **⛔ USER'S METHODOLOGICAL REQUIREMENT (09-16): total cost = (#candidates) × (per-candidate
  analysis); a theory that only makes per-candidate analysis exact/cheap (0.5 ms) is NOT what is
  needed — the paper's theory must REDUCE THE NUMBER OF CANDIDATES (set-level pruning / dominance
  without enumerating gjlds). The difference-constraint calculus below attacks the per-candidate
  factor and the tightness of bounds; its B&B still visits candidates. Treat it as a tool for
  exactness, not as the answer to the user's question.
- **SET-LEVEL PRUNING: ENVELOPE TEST + ORACLE CEILING (09-16, `envelope.py`, `exp_envelope.py`,
  `figures/exp_envelope.json`; 30 small chains, pools [10,20,30]/[10,30,50,100], N=3..5, every gjld
  enumerated under the CORRECTED semantics: one-shot, local register, JLD-designated remote flows via
  GCL, no contention).** Envelope test = for ejld p of edge e, ONE constraint graph where every other
  edge is replaced by its set envelope (precedence rows: stalest read; overwrite rows: freshest read;
  age rows: freshest composed source) — infeasible ⇒ p dead in every completion, D* ≥ L ⇒ p
  impossible in every completion; witness "p + freshest others" with D^max < L ⇒ p in a certified
  gjld. Cost Σ|S_e| Bellman-Fords. **Results over 781 ejlds: oracle-dead 324 = envelope-dead 324;
  oracle-impossible 361 vs envelope 353 (98 %); Step A (junction-aware, sink) 36 and UNSOUND (11
  deletions of ejlds that sit in a possible gjld — interior pivot again); certified-membership
  witness 107 vs oracle 267.** ⇒ set-level deletion is essentially SOLVED by the envelope (≈ the
  oracle), BUT the oracle ceiling itself is low: among the 19 instances that have any realizable
  gjld only 18 % of ejlds are deletable at all; the raw→possible reduction (1 %–100 % of raw,
  typically 20–60 %) lives at the COMBINATION level, not in the edge sets. So the candidate-count
  theory the user wants must classify combinations without enumerating them (DP over the chain
  with per-job state), not delete ejlds.
- **`PRUNING_THEORY.md` (09-17) = the self-contained write-up of the candidate-reduction theory**
  (four classes, Lemma 1 envelope soundness, Lemma 2 witness, Lemmas A/B monotonicity, the
  minimal-certified-antichain theorem, procedure, comparison table vs compositional).
  `exp_prune_main.py` re-runs the user's main experiment (identical `draw_chain` draws, NONHARM,
  all-local, L = Σ distinct) with envelope + exact classes + minimal antichain, compositional on the
  same gjlds → `figures/exp_prune_main.json` / `.log`.
- **MAIN EXPERIMENT REDONE WITH THE NEW PRUNING (09-17, `exp_prune_main.py`, same draws as
  `singlechain_enhanced_n5_10`, NONHARM, all-local, L=Σdistinct, 10 chains/N, exact ≤5e4 else 5000
  samples): after-envelope/raw 46/21/14/16 % (N=5..8) vs compositional possible 46/26/31/43 %;
  exact POSS/raw 16/9/5/0.03 %; CERT/raw 4/2.4/0.3/≈0 %; chains with a certified gjld 10/10, 10/10,
  9/10, 5/10 vs compositional 5/10, 2/10, 1/10, 0/10; minimal certified antichain median 1, max 9.**
  Table in `PRUNING_THEORY.md` §5. **`--net` variant (random placement + designated flows through a
  fixed GCL, one-shot):** envelope alone cuts raw 1.4e5/6.1e4/3.1e4/4.9e7 → 4.6e3/47/59/342 (≈ the
  exact REAL counts 6.1e3/46/60/315); compositional possible still keeps 24–45 % of raw (ignores the
  network) and claims safe gjlds in chains with NO realizable gjld; 3–7 of 10 chains have no
  realizable gjld at all under one-shot (t=0 effect). `exp_prune_main_net.json`, §5.1.
- **⭐ FRESHNESS-ORDER STRUCTURE = THE CANDIDATE-REDUCTION THEORY (09-16, `exp_order.py`,
  `figures/exp_order.json`, 30 fully enumerated chains, corrected semantics, no contention).**
  Order: g ≤ h iff every read of h is at least as fresh. Measured: (A) certified (D^max < L) is an
  UP-SET among realizable gjlds (8 violating pairs out of millions, all from the local-register
  overwrite row); (B) realizable is a DOWN-SET (0 violations in 29/30 instances; 408 pairs in
  [10,30,20,30], again the overwrite row); possible (D* < L) is neither. Both A and B are provable
  under designated-flow / buffered semantics (fresher ⇒ later source; staler ⇒ looser precedence).
  **Corollary: ∃ certified ∧ realizable gjld ⇔ some MINIMAL element of the certified up-set is
  realizable** (h ≤ g minimal, B gives realizable). Held 30/30. Sizes: raw 21,284 → certified
  1,375 → minimal certified 64 (0.3 % of raw). Minimal = every read as stale as it can be while
  still certified = loosest precedence = most likely schedulable. This is the answer to "final gjld
  set small and classified": check the antichain of minimal certified elements first; the rest of
  the up-set is certified and realizable-by-monotonicity below any realizable element; possible
  \ certified needs exact checks (suffix B&B); impossible is deleted by the envelope.
  OPEN: direct (non-enumerative) generation + counting of the minimal elements (per-sink source
  thresholds θ_m, stalest-read backward construction); handling of the register-overwrite corner
  cases in the proofs.
- **⛔ NEGATIVE RESULT 09-21 — GCL SLOT-CAPACITY PRUNING DOES NOT BITE ON SINGLE CHAINS
  (`exp_capacity.py`, `figures/exp_capacity.json`).** Idea: JLD-designated flows ⇒ #flows of an ejld =
  #distinct reads; per (link, queue) frames-to-slots is a convex bipartite matching (EDF over slots
  exact per link, necessary across hops); demand is ADDITIVE over edges ⇒ exact Step-A-style set
  deletion / convolution counting on the network dimension. Measured on the 40 --net chains
  (TG=5, OPEN=2, hp≤300 ⇒ 120 slots per (link,queue) per HP): 0 of 29,860 ejlds deleted at set level,
  and every contention-free realizable gjld also passes the per-link slot matching (20/20 chains with
  REAL>0). Reason: one chain loads a link to at most 3–33 % of its slots even if every ejld reads the
  maximum number of distinct producers. Capacity can only matter for multi-chain DAGs, much narrower
  windows, or multi-slot frames — not in the user's single-chain setup. Do not re-try there.
- **⛔ USER VERDICT 09-21: "等于 0 理论贡献".** Per-gjld analysis = Verucchi EST/LFT; envelope =
  singleton consistency; freshness lemmas = folklore; GCL contention unused. Status: NO paper-grade
  pruning theory exists yet. Remaining candidates: (1) direct construction + count of the minimal
  certified antichain with a proof (generation without enumeration); (2) complexity result
  (poly special case or NP-hardness of certified+realizable gjld search); (3) contention-aware
  exact pruning for multi-chain DAGs where link capacity actually binds.
- **BECKER ET AL. RTCSA'16 ("Synthesizing Job-Level Dependencies for Automotive Multi-Rate Effect
  Chains") = THE CLOSEST PRIOR WORK TO THE CERTIFIED / MINIMAL-ELEMENT IDEA (user brought the PDF
  09-21, asked "does our theory contain their D'/R' quantities?"). Mapping, checked against the paper:**
  Eq. (1) `Follows` = our per-consumer window (1st conjunct = `p_latest` timing feasibility, 2nd =
  `p_oldest` freshness floor); `D'_min(k,l | i,j) = max(D_min(i,j)+C_k, D_min(k,l))` (path-local
  earliest finish given the chosen predecessor) = the forward pass of `dacalc` (P rows) — **NOT in
  `build_ejld_set`'s per-edge windows, which use the producer's RELEASE: that is exactly why dead
  pairs exist; the envelope / pair / gjld levels recover it**; `R'_min`/`R'_max` (JLD-imposed earliest
  consumer start / latest producer start, min over the producer's JLD consumers) = precedence rows +
  ALAP pass = the user's `LS_i = min(d(P_i)−W, d(C_first)−2W)`; "changing `R'_max(i,j)` shrinks
  `D_max(i,j−1)`" = the register overwrite row (I) combined with the backward pass; the "logical
  boundary" = designated read; `maxLatency = R_max(leaf)+C − R_min(root) = d(leaf) − r(root)` = the
  certificate quantity (T5 on a local single chain); `minLatency` uses ONE hop of coupling only
  (looser than the exact D*); `lmax` of a constrained system = worst age of the FLOOR gjld, because
  the constrained propagation tree is the up-set generated by Ψ (Lemma A). Their Lemma 1 (latency
  monotone in the consumer index for a fixed producer) is the dual of the per-sink threshold θ_m.
  **Sec. VI synthesis heuristic** (add JLD `(k+1,l)` at the highest node with mixed valid/invalid
  children = force one read one step fresher) = greedy ascent in the freshness order into the
  certified up-set; its stated objective "all age constraints met while the introduced constraints
  are minimized" IS a minimal certified element. It returns ONE solution, "unsuccessful" does not
  prove infeasibility (their footnote 1), schedulability and the network are ignored, and the model
  is periodic (job set extends past the HP boundary; ours is one-shot). ⇒ **Positioning for the
  antichain direction:** exact characterization + construction/count of ALL minimal certified JLD
  sets (Becker's target object) + the theorem that schedulability (CU contention + fixed GCL) needs
  checking only there. Candidate experiment (NOT run, user is still in clarification mode): Becker's
  "constrained latency" frontier (their Fig. 9) vs the exact certifiability frontier on identical
  chains — how often their "unsuccessful" is wrong, and how far their single solution is from the
  antichain.
- **THEORY LAYER (09-15, user asked for "a strong, computationally efficient theory"; `THEORY.md`,
  `dacalc.py`, `exp_theory.py`): a difference-constraint calculus for JLDs.** T1: for a fixed gjld,
  realizations with age bound D = solutions of a monotone system (lattice, ASAP/ALAP extremes; GCL as
  a monotone map; zero node pinned to 0). T2: `D*(g)` = max cycle ratio (fixed weight / #age edges)
  of the constraint graph — compositional bounds are ratios of cycles confined to a segment, interior
  pivots have no age edge (the unsound term explained). T3: induced ("latest available") reads
  dominate every JLD a schedule realizes ⇒ in TT settings the JLD is an output. T4: suffix
  relaxations + prefix ΣC are admissible/monotone/exact at w=N−1 ⇒ sink-to-source B&B (optimum ==
  CP-SAT 36/36; nodes 286 vs 7.6e3 raw at N=8). **T5: worst-case age over all deadline-feasible
  realizations = longest path in the graph without age edges — the EXACT certificate** (0 mismatches
  vs CP per-sink maximisation, 0.16 ms/gjld). Validation: 1497 (no net) + 624 (GCL) + 587 (worst
  case) gjlds, 0 mismatches vs CP-SAT. Effect at α=1: compositional certificate certifies 0 gjlds
  for N≥6, exact certifies 48/1128 (N=6) … 2040/2374 (N=8); compositional slack above the exact
  worst case grows 0→1.9 α while the exact interval `[D*, D^max]` stays 0.3–0.6 α. Critical cycle
  had k=1 age edge in every measured case (multi-sink cycles exist but were never critical).
  ⚠ T3-descent (schedule→induced reads→optimal schedule→…) is only LOCAL: hits the CP optimum on
  14/36 chains, far above it otherwise (202 vs 6) — the calculus makes evaluation and bounds exact
  and polynomial; the SEARCH is still B&B (T4) or CP. Single-chain contention-free optimum
  complexity: open.
  Freshest gjld minimises the compositional UB but is DEAD in 18/30 chains — the compositional
  "safe exists" can rest on a candidate with no realization.
- Scripts: `exp_scaling.py` (N sweep, `w1|t4`, `wrap|oneshot`), `exp_groundtruth{,2}.py` (per-gjld
  exact vs analytic), `exp_frontier.py` (α frontier), `exp_heuristic.py` (baselines vs exact),
  `exp_dag.py` (DAG scaling), `exp_scalable.py` (full/hint/prune/twophase on DAGs), `plots.py`
  (→ `figures/fig_*.png`), `heuristic.py`, `scalable.py`, `dag.py`. W=T/4 runs use random
  placement and reach CU utilisation >1 at N≥8 — instance-generator artefact, not a solver result.

### ⛔ 09-30 → 10-05 PIVOT: GCL is CO-SYNTHESIZED; the TSN challenge is the FIFO queue (read before the 09-28 material)

- **Advisor ruling (09-30):** a GIVEN GCL is not the setting. Output = JLDs + compute schedule + network
  schedule + GCL. Frame sizes and PCP (queue) per flow stay GIVEN — never present changing them (or
  splitting frames) as a fix. Every producer job sends one frame; one send time per frame (not one
  periodic offset per flow) is the default (user, 10-05). The 09-28 fixed-GCL framing
  (`NETWORK_THEORY.md` / `NETWORK_METHOD.md`, arrival step functions) is superseded as the problem
  statement; its monotonicity lemmas still hold.
- **What makes a link different from a CU:** a TT table on a CU picks a JOB; a GCL picks a QUEUE, inside
  a queue the order is FIFO, closing a gate holds the whole queue. So frames of one queue cannot
  overtake along shared hops. With equal-size frames and idle links FIFO loses nothing; it bites with
  unequal frame sizes or contention.
- **Counterexample (figures + notes in `meeting_slides/09-30/`):** A→B (frame f 3 ms), C→D (frame g 1 ms),
  A (C=1), C (C=3) on CU1, B (C=1), D (C=3) on CU2, all T=d=10, one FIFO queue at SW1, idle links.
  JLDs {(A0,B0), (C0,D0)} are schedulable on a plain network and NOT on TSN for any compute table.
- **Vocabulary fixed by the user:** "invalid" = "not schedulable" = no feasible schedule (deadlines +
  every dependency realized). Do not rename. The user dislikes "JLD_G": use Becker RTCSA'16's form — a
  JLD (k,l) is between two COMPUTE jobs ("l uses data of k or later"), the design object is a SET of
  added JLDs, as few / as weak as possible; network jobs belong to how a remote JLD is realized. A full
  per-consumer assignment is only an internal normal form. Do not use "due", "floor", "disjunctive
  graph", "state-augmented" with the user; say "must arrive by t", "earliest/latest start".
- **Method direction (agreed at high level):** keep Becker's interval calculus (Rmin/Rmax = earliest /
  latest start, Follows = candidate list, a JLD adjusts intervals), extended by (1) rows for network
  jobs (frame on a link), (2) a same-queue rule: for two frames of DIFFERENT flows in one queue, try
  both orders; fix an order only when the other has become impossible; on TSN one order holds for the
  whole shared path (impossible on any shared port ⇒ impossible) and also for the enqueue instants at
  the first shared port; both impossible ⇒ the JLD cannot be added. **Terminology (user, 10-05):
  "Follows" stays PAIRWISE and requirement-independent (can this consumer job read this producer
  job; TSN enters it only via transmission time). The FIFO effect is NOT part of Follows: it is the
  check that a SET of JLDs can be scheduled together, run each time a JLD is added. Never say
  "Follows depends on the JLDs already added".** (`TSN_TABLE_EXAMPLE.md` and `candidates()` in the
  example still compute the list on the current table and word it the old way — reword if revised.)
  JLD selection stays sink-to-source (minimal safe). Schedule afterwards: decide the
  remaining pairs earliest-first, start = earliest start; CP-SAT only as fallback (`cosynth.py` would
  first need FIFO, free frame times, all-send).
- **Worked example (10-05):** `tsn_table_example.py` (table engine: arcs + propagation, pair probing,
  `fifo=True/False`, schedule + independent `verify`), `tsn_table_example_figs.py`,
  `TSN_TABLE_EXAMPLE.md` (step-by-step, 11 figures `figures/tsn_ex_*.png`). 3 ECUs / 2 switches, flows f
  (3 ms, from ECU1) and g (1 ms, from ECU2) merge at SW1 and share L3, L4; S(10,2)→A(20,4)→F(20,3),
  B(10,1)→H(10,5), hp 40. Main run (both L=25): JLDs (S2,A1), (A1,F1), (B1,H2), (B2,H3); the pair
  (g2,f1) is fixed by L4 while both orders were possible on L3; verified schedule, ages 18 and 15.
  What-if L(B→H)=15: on TSN B3 is not on H3's candidate list (g3 is behind f1, arrives 36 > 35) ⇒ no
  solution; on a plain network (`fifo=False`) a schedule exists (g3 overtakes f1 on L4). This is a
  single-example prototype, not a general implementation: CU pairs are left to the scheduler, the
  sink-to-source selection is hard-wired to the two chains, no experiments yet.
- **⛔ USER RULING 10-05: the two-frame (pair) rule is NOT a methodology** ("巨大漏洞"; exact only for
  two frames; equal-length frames is not an assumption; several queues exist). Do not build further
  on toy-only rules.
- **GENERAL CHECK (10-05): `tsn_merge.py`.** Input = a set of JLDs `(edge, k, l)` (edge = flow name
  or a local edge in `Instance.locals`); output = "certainly not schedulable" or "not rejected"
  (necessary condition only). Table rows = compute job / frame on a link with earliest + latest
  start. `Checker` is INCREMENTAL: `add_jld()` adds one JLD (arc + propagation), `run()` iterates
  the rules to a fixpoint, `copy()` for try-and-undo, `trace=[]` records every step with the table
  at that moment; `check()` is the from-scratch wrapper. **Rule 1** = per resource (link OR CU)
  the streams (flows / tasks) are ordered chains; a table over "how many rows of each stream are
  done" enumerates ALL fitting arrangements EXACTLY for that resource (any frame lengths, all
  queues of the link in one table) and returns exact earliest/latest starts + every always-true
  order (`merge_dp`, equal to brute force on 3000 random resources: `exp_tsn_merge.py selftest`).
  **Rule 2 (TSN)** = same-queue frames: a frame that surely reaches the first shared port first is
  ahead, and an order holds on every port of the contiguous shared path. `pairs=True` = the OLD
  pair probing, kept only as a baseline. `exact()` = CP-SAT referee of the same model (FIFO
  boolean per same-queue frame pair; `compact=True` = smallest sum of starts);
  `exp_tsn_merge.py anchor` = the 09-30 counterexample (pair rule does NOT reject it; rule 1 on
  links + rule 2 do). Refactor regression: 38,676 stored verdicts reproduced, 0 mismatches.
  **Results (`TSN_QUEUE_CHECK_EXPERIMENTS.md`; `exp_tsn_merge{,_stress,_scale}.py` →
  `figures/exp_tsn_merge*.{json,log}`): 7,321 random JLD sets, 2,748 not schedulable, 0 wrong
  rejections at every level.** Two rules catch 2,722 (99.1 %); old pair rule alone 1,274 (46 %);
  two rules + pair probing 2,739. Split: plain-network failures (link + CU capacity) 2,646, two
  rules catch 2,638; **FIFO-only failures 102, two rules catch 84 (82 %), + pair probing 101.**
  So (a) the bulk of unschedulable sets is capacity, FIFO-only is < 4 % (0.2–0.4 % of the
  plain-schedulable sets in the random profile, 4.5–6.2 % in the stress profile); (b) of the 26
  misses 18 are FIFO-only, and pair probing recovers 17 of them, because it is one level of "try
  an order and propagate across all links" — exactly what per-link tables lack. ⚠ I first told the
  user the pair rule was "basically useless" (17 of 2,748); that is true overall but wrong for the
  TSN-specific class, and I corrected it. OPEN DECISION (user's): keep "try one level" as a third
  rule, or build a joint table over a shared multi-hop segment. Per profile: random (4–6 flows,
  1/2/3 queues, hp 60) pairs 54/24/7 %, rule 1 links only 67/75/71 %, + rule 2 67/76/75 %, two
  rules 100/100/100 %; stress (own CU per task, frame lengths 1–6, 1/2 queues) two rules 99/98 %,
  FIFO-only 85/76 % (pairs alone 73/2 %); 8/10/12 flows (2 queues, 119–176 rows) two rules
  98/100/100 %, links only 60/76/48 %, 34/72/164 ms per set vs referee 125/131/164 ms.
  Caveats: instances are independent two-task edges, JLD sets are random (not produced by the
  latency construction), ≤ 12 flows, "0 wrong" is relative to a referee that shares the model; in
  `exp_tsn_merge_scale.log` the rows "table only" and "interleavings per link, link as a plain
  resource" were not run and print 0.
- **CONSOLIDATED DOC (10-06, user-requested) = `jld_pruning/cosynth/METHOD_WALKTHROUGH.md` (Chinese, the user keeps it) + `METHOD_WALKTHROUGH_EN.md` (English, for the advisor; same structure and numbers, keep both in sync)**: JLD → set → DA-guaranteed → schedulable (FIFO counterexample) → two facts / minimal sets / theorem → GENERATE (pseudocode + full trace on A5→B10→C20) → CHECK (table, PROPAGATE, Rule 1, Rule 2, pseudocode, full run on the f/g/h example incl. the rejected 4th JLD) → why it misses → both experiment tables → open items → index. Chinese, plain words, every step with an example; figures are relative links into `meeting_slides/10-07/`, `meeting_slides/09-30/` and `figures/`. Keep it in sync when the method or numbers change.
- **WALK-THROUGH DOC = `TSN_QUEUE_CHECK.md` + `tsn_merge_example.py` (→ `figures/tsn_walk_*.png`).**
  ⛔ User feedback 10-05 on my first two versions: "还是太跳", "完全想不清楚", "不要默认 jld 给定了,
  直接从生成 jld 这一步, 我一步步过完了才能懂". The doc therefore starts at the latency requirement
  and is strictly linear: (1) table, every number derived; (2) Follows, pairwise; (3) latency bound
  → "at least which producer job" (+ every consumer job reads real data if its list is non-empty;
  weakest JLD; skip a JLD already guaranteed by the previous job) → JLD list; (4) the two rules;
  (5) rules on the table without JLD; (6–8) add one JLD at a time = direct effect, then rules;
  (9) JLD set + schedule (CP-SAT) + independent verification; (10) tighter bound → 4th JLD rejected.
  Example: f: A→B 3 ms q0, g: C→D 1 ms q0 (ECU1/ECU2→SW1→SW2→SW3→ECU4), h: E→F 4 ms q1
  (ECU3→SW2→SW3→ECU4), hp 20, own CU per task. L = 30 everywhere ⇒ JLDs (A0,B0), (E0,F0), (C0,D0),
  all accepted, schedule exists. Key deductions: step 5 f0 surely enters SW1's queue before g1 ⇒
  ahead on three ports; step 7 the SW3>ECU4 table (f0, h0 of the other queue, g1) ⇒ g1 cannot
  start before 17 (pairwise it could start at 14); step 8 g0 before f0. L(C→D) = 20 ⇒ D1 needs C1;
  Follows(D1) contains C1, but adding (C1, D1) empties D1's row (g1 arrives 18, D1 latest start 17)
  ⇒ no JLD set meets the bounds on TSN; on a plain network a schedule exists (g1 overtakes f0 at
  SW3); the old pair rule reports nothing (it never looks at h). NOT in the example: CU sharing,
  chains of 3 tasks (the "hand the requirement back, retry on rejection" loop is not yet written
  on top of `Checker`), a rejection followed by an alternative JLD.
  OPEN: sink-to-source construction for longer chains / DAGs on `Checker`, the third-rule decision
  above, table size (cap 4e5 states never hit yet), formal proof.
- **⛔ PAPER MODEL IS PERIODIC (10-11, user's choice; supersedes the 09-16 "no previous-hyperperiod
  reads" ruling FOR THE PAPER `paper writing/main.tex`):** same schedule every hyperperiod, every
  job and frame confined to one hyperperiod, a read may refer to the preceding hyperperiod
  (negative index, `alpha_{e,k-n_i} = alpha_{e,k} - H`, available by t=0 by (S1)). Hence every
  consumer job reads something and every sink job has a data age; guaranteed read `g_Psi` has
  baseline −1 (no ⊥, no exemptions), `g_Psi(e,l) = g_Psi(e,l+n_j) − n_i` for l<0; threshold
  `theta_E(l)` is unclamped (negative allowed; two-task chain needs no JLD iff theta ≤ −1); JLDs
  only on current-hyperperiod jobs (a JLD on job −1 is realized by every feasible schedule);
  Follows lists k ≥ 0 only. **JLD-SET FORM (user decision, 10-11 evening): a JLD set is COMPLETE
  — at most one JLD per consumer job, entry `Ψ(e,l)` = its producer index or −1 (= no constraint),
  `Ψ(e,·)` non-decreasing (normal form; equivalent to any sparse Becker-style set by carrying JLDs
  over to later jobs). Individual JLDs keep Becker's arrow notation `τ_i →^{(k,l)} τ_j` (macro
  `\jld`); the triple (e,k,l), `g_Ψ`, and the Inheritance lemma are GONE (eq. `rd_S(e,l) ≥ Ψ(e,l)`
  replaces them).** **PAPER STRUCTURE 10-12: 3 JLDs → 4 Minimal DA-Guaranteed JLD Sets (lead +
  order + 2 monotonicity lemmas + theorem + corollary + Scope) → 5 Methodology (5.1 Overview, 5.2
  Timing table + Follows, 5.3 Construction + Lemma "Minimality test" (one-step lowering, proved via
  Lemma up) + Proposition "Output of the construction" + Algorithm Generate, 5.4 Check: adding a JLD,
  Rule 1, Rule 2, fixpoint + Algorithm Check, Soundness, Incompleteness) → 6 Evaluation → 7 Related
  Work → 8 Open Issues. The FIFO section and the counterexample were DELETED (user: evaluation's
  FIFO-only counts are the evidence). In the PAPER `Follows` has ONE condition (earliest
  availability ≤ consumer's latest start; Becker's overwrite condition dropped because an older
  producer is a weaker JLD) — the CODE (`tsn_merge.candidates`) still uses both conditions.
  Construction cases: (i) inherited entry already meets req ⇒ no alternative; (ii) all k ∈ {c} ∪
  Follows>c with reach ≥ req, increasing, requirements passed to τ_{q-1,k} (shift +n_1 if k=−1),
  source task ⇒ only smallest; outputs filtered by the minimality test. User style rulings: no
  "lies strictly below"-type casual phrases; proofs short but every step justified; Ψ' not Ψ''.**
  Check and experiments unchanged. ALL examples were deleted from the
  paper on the user's order (red `	odo` placeholders remain; `fig:jld` kept); write new ones
  only when asked. `tsn_merge_example.py` / `TSN_QUEUE_CHECK.md` / 10-07 slides still use the
  first-hyperperiod model.

- **TESTBED VALIDATION DONE (10-19, `jld_pruning/cosynth/TESTBED_PLAN.md` §4b–4d = the record).** The method
  (Generate + Check + CP-SAT, `testbed_pipeline.py --big`) was run on the real testbed (3 ES, chain of 8 DE-IP
  switches, `Remote Runbook.md`): **14 real Autoware tasks, 17 flows (frame sizes = max UDP datagram measured in a
  capture, incl. the harness→planning_evaluator reference trajectory 9.3 KB), 9 chains, L = Σ distinct periods; the
  simulator is modelled as the vehicle (source task `veh`, gate→vehicle = actuator output) so the task graph is
  acyclic** (user rulings: Autoware tasks only, no synthetic tasks, keep all 8 switches, no cycles). Synthesized
  GCL (`testbed_out/make_gcl.py --cycle=10000`, class-6 windows `[t_hop−(WCET_src+150 µs), t_hop+len+200 µs]`):
  14/14 JLDs realized every cycle, 9/9 bounds met, measured max DA within 1 ms of the model's prediction (final run
  TBBIG7, 398 hyperperiods; the earlier all-open and half-cycle-shifted comparison runs are recorded in TESTBED_PLAN
  but the user ruled out doing more of them). Hardware facts: **DE-IP class queue = 31 frames** (`tx_errors` =
  `Q DROP`); hosts are unshaped (publish anywhere in [start, finish]) so narrow windows overflow it; GCL cycle
  must divide 100 ms and be ≤ 16 ms (10 ms); `~/` remaps in `chain_node.sh` are shell-expanded — use absolute
  names. Pipeline fixes made for the big instance: an entry fixed by an earlier chain is RAISED when a later
  chain needs more (then lowered to minimal); send-at-finish is a burst window when a job has several flows.
  Switches' original state is GatesEnabled: NO (restore with `tools/disable_gates.py`). Analysis: `analyze_big.py`
  (walk through measured reads; the old harness-stamp shortcut was wrong for E1). **Two traffic classes also work
  (TBBIG11, identical results): queue by CONSUMER task (`Q7_CONSUMERS`), fixed Cyclone ParticipantIndex per
  process (`testbed_out/make_cfg.py` → cfg xml + `tsn_q7_<host>.sh` tc rules), two-class GCL. Traps: tc flower
  cannot see ports of IP fragments → Cyclone MaxMessageSize 1450B (DDS-level fragmentation); address-only peers
  probe ~100 ports at start-up and the 31-frame queue drops the pings → peers with explicit ports + SPDPInterval 5 s.**
  Paper evaluation section not yet written from these tables.
  **10-19 late night (TESTBED_PLAN §4f–4g):** observers removed (passive capture `run_tb_cap.sh` + `analyze_cap.py`);
  stalls root-caused (per-job log `write()` blocking in D state → 8 MB in-memory log; reliable-ACK waits → Cyclone
  heartbeat 10 ms; DDS threads at FIFO → job thread only; `ctrl_period` 20 ms); **host-side time-aware shaping**
  (`make_host_tas.py` → software taprio per NIC with the schedule's first-hop windows; txtime-assist/etf unusable);
  switch windows narrowed to `--hostshaped` −150/+200 µs (class gates open 15 %). Final runs TBBIG26 (±700 µs) and
  TBBIG28 (−150/+200): 14/14 JLDs, 9/9 bounds, 0 jobs outside slot. Three causes of "late frames", none the method:
  host/GCL artefacts from different schedule versions (redeploy everything after regenerating), probing an idle host
  without the C-state cap (+100–200 µs RX wake-up), GCL installed before PTP settled (install it last). **Two Claude
  sessions must never drive the testbed / this working directory at the same time** (it happened 10-19 19:17–19:44).
- **TESTBED, FINAL STATE (10-19 night, TESTBED_PLAN §4f, final run TBBIG26 = the numbers in `meeting_slides/10-21`).**
  (1) **Host-side shaping is done** (user: "主机这个肯定要做的"): `testbed_out/make_host_tas.py` → `host_tas_<host>.sh
  on|off` = Linux software `taprio` per host NIC (CLOCK_TAI, cycle 100 ms, base = a TAI second = hyperperiod start),
  class 7 → tc0/queue 0, class 6 → tc1/queue 1, rest always open; windows = the schedule's first-hop instants
  `[s, s+len+200 µs]`; `make_cfg.py` rules now `skbedit priority 7/3` + VLAN PCP; `DDS_TX` 25 → 300 µs. Hardware
  launch time (taprio txtime-assist + I210 etf offload) was tried and DROPPED (every packet incl. PTP gets a launch
  time; etf expiry drops; the offload toggle resets the NIC/PHC → GM ptp4l FAULTY). `on/off` restart PTP like
  `tsn-gptp launchtime` (GM = ES1 first, then ES2/ES3, verify PASS). (2) **Stalls eliminated** (user: "彻底杜绝"):
  the 123/20 ms stalls were the job thread's line-buffered log `write()` blocking in D state (trace-cmd on the task
  cores); `tt_load.cpp` now `setvbuf(_IOFBF, 8 MB)` + mlockall; TBBIG23–26: 0 jobs outside their slot, max
  start−planned 16 µs, 0 D-state switch-outs. Also: `-p=ctrl_period:=0.02` (the controller publishes from a 30 ms
  timer, otherwise its second job published in only 2/3 of the hyperperiods); stop_filter legitimately publishes
  3×/hyperperiod (job at 0 has no new odometry). (3) **Measurement = passive capture** (`run_tb_cap.sh` +
  `analyze_cap.py`, observers removed; RTPS parsing, stream→flow matching by consumer port + planned phase + size
  + rate; `f_sd` is 104 B, the 988 B was rosout). (4) **The DE-IP switches' gate cycle keeps a 0.7–3 ms phase
  offset against the hosts after any PTP disturbance** (GM restart, ES3's chronic ~300/day announce timeouts)
  while `deptp_tool` reports ns offsets; re-installing the GCL re-aligns it. Hence `make_gcl.py --hostshaped
  --early=700 --late=700` (`gcl_tb_big_hosttas.json`) and **install the GCL LAST, after PTP has settled**
  (TBBIG25 violated this → ES3 frames +3.1 ms; TBBIG26 obeyed it → all on time). `GUARD` 300 → 1000 µs (one
  missed read with 425 µs real slack). Final schedule: olf 3, track 7, pred 10, cruise 13, vs 16, pv 22, ctrl 27/50,
  gate 31, veh 0/25/50/75, sf 0/25/50/78, sd 56, cv 33, pe 13; cores ES1 c1 pv,sd / c2 vs / c3 cruise,sf, ES2 c2
  track / c3 pred,cv, ES3 c2 ctrl / c3 olf,gate / c4 veh,pe. Testbed restored at the end (gates NO, original
  mqprio+etf, PTP PASS ×3, tc rules removed).
  **10-20 (TESTBED_PLAN §4h, `TBBIG29`/`TBBIG30`):** `make_cfg.py` now sends every non-flow IP datagram to a peer to
  PCP 5 (per-peer catch-all, pref 1201..) so classes 6/7 carry only scheduled frames (residual: Cyclone HEARTBEATs to
  class-7 consumer data ports, same port as DATA). TBBIG29 failed with all ES3 flows +3.6 ms although `gcl_verify` was
  0 DIFF — the switches' gate cycle PHASE was off after the first GCL install (ES3 had been GM for 2 s during its
  `host_tas on`); re-installing the GCL fixed it (PCP-7 probe ES3→ES1 arrival −departure 0.8–2.9 ms → 50–180 µs).
  **New pipeline step: after the GCL install, probe ES3→ES1 with PCP-7 UDP and require < 200 µs, else re-install.**
  TBBIG30: 14/14 JLDs, 9/9 bounds, max DAs = TBBIG28 to 0.1 ms. Chain figures (planned vs measured, one hyperperiod,
  `testbed_out/plot_chains_tb.py` → `runs/TBBIG28/figs/`) show why measured DA ≈ planned (−(WCET−exec) of the sink):
  a time-triggered table starts every job at its planned instant whatever the utilization.
- **BIG2 (10-21, user: "先把眼下这个跑通") = the WHOLE periodic data path of the planning simulator, 25 real Autoware
  tasks on 2 cores, our schedule executed on the testbed — DONE in two valid gated runs (`TBBIG2_9`, `TBBIG2_12`).**
  `testbed_out/big2_instance.py [2cores|3cores] [gen_s] [cp_s] [--nocheck] [--one-to-one]` (instance, loads, Generate +
  CP-SAT, JSON + run table; reads measured WCETs from `big2_wcet.json`), plan `testbed_out/BIG2_PLAN.md`, run record
  `TESTBED_PLAN.md` §4i, testbed files `testbed_out/big2/` (chain_node entries, env helper, local bring-up, stats,
  `big2_preflight.sh`, `out/` deploy artefacts, `runs/TBBIG2_{9,12}/` logs). Placement 2cores: ES1 cpu1 = 13 planning
  tasks 57 %, ES3 cpu2 = 11 tasks 25 %, harness ES1 cpu6; Generate 90 nodes 0 s + CP-SAT OPTIMAL 2-3 s, 34 JLDs; the full
  Check offline (86 nodes, 36 checks, 2 rejected, 540 s) accepts the SAME set. **Result (both runs; 1098 / 1078
  hyperperiods): car engaged, 3 laps; 5 / 4 jobs outside slot (lap-restart re-plans); every flow matched, arrival−planned
  36–86 µs (class 7) … ~1 ms (class 6 from ES3); 11/11 measurable chains within L (E1 82 ms measured vs 84 planned vs L
  150; violations only at lap restarts); sequence-number attribution 0 gaps.** Measured WCETs (ms): bpp 8.8, bvp 2.2 (4
  modules via `BVP_MODULES`; the 7 defaults cost 50–95 ms), ebs 4.7, popt 7.2, mvp 11.6, monitors ≤ 1.
  **Load-bearing findings:** (1) `tsn_merge.Checker.copy()` built a base `Checker`, so a copied `TableChecker` ran the
  full Rule 1 (`merge_dp`, 29 s per 14-stream core) — "no schedule in 900 s"; fixed with `type(self).__new__(type(self))`
  (the sim's `ours_table` rows have the same bug: mislabelled, `ours` unaffected). (2) **A constant 10.85 ms per bvp job
  (bpp +3, mvp +2 ms) on the shared FIFO core = Autoware's 10-ms transform-lookup timeout** on the "now"-stamped dummy
  pointcloud/grid of the env helper (the TF buffer is fed by a normal-priority listener thread starved under the FIFO
  jobs). Two fixes verified: the core split (`tt_load` `TT_JOB_CPU`: job thread on the compute core, middleware threads
  on the sibling hyperthread — run 9) or dummies stamped 50 ms in the past with plain pinning (runs 10/12, deployed
  config). (3) **DDS control submessages (HEARTBEAT/ACKNACK/GAP go to the reader's DATA port) in class 7 overflowed the
  31-frame switch queue** (run 11: ES3→ES1 odometry gone 3.7 s, 309k Q DROP) → `make_cfg.py` u32 rules on the first RTPS
  submessage id (offset 48, prefs 901..) send them to class 5; class 7/6 then carry DATA only (rule counts cnc 56, es2 0,
  rs 42). (4) **The 13:26 VS Code extension restart left the previous claude.exe alive: it ran TBBIG2_9, restored the
  testbed at 13:36 and wrote records while the new process continued (its runs 9/10 were ungated).** Before any run:
  `tools/big2_preflight.sh <gcl.json> 56,0,42` must print PREFLIGHT OK (gates 8/8 + 0 diffs, taprio ×3, rule counts, PTP
  ×3, no run scripts) and `tasklist` must show ONE claude.exe.
  **Other rules learned the hard way:** ONE map loader (three crash bpp on the 2nd setMap) and
  `make_cfg.AUTO_INDICES["cnc"]=[0,1]` (else the cnc loaders are in no peer list, the map never arrives and the mission
  planner answers "route cannot be set in the current state" — not a mode problem); never `dag_driver --no-mode` (the
  transition manager's own transition times out after 10 s and the gate stops the car; A/B B8 vs B9); re-publish
  `/initialpose` every 2 s until odometry flows; the scenario lives in the MAP frame (route lanelets 9235…9205,
  `map/route_map.csv`, `map/poses.json`, lap loop by teleport within 12 m of the goal, longest forward lanelet path only
  128 m); E10 uses veh→aeb (AEB reads the sim's VelocityReport locally; instance fixed, deployment not regenerated);
  mvp/soc cost 25–30 ms when the car sits near the goal. **Probe the ES3→ES1 class-7 phase right before every run**
  (`phase_sweep.py 7 192.168.0.10 7457 1.32 76.32 25` on ES3 + tcpdump on ES1 started 3 s earlier; arrival−send
  ≈ 0.03–0.3 ms): the gate phase drifted twice today and ES3's clock sat ~49 ms off once right after a rebuild there.
  Rebuilds: ES1 colcon in `ws/`; ES3 = tarball staged from `ws/src/dist_pkg` + `big2/patch_cmake.py` (dag_driver optional)
  + `rs_build.sh`. `analyze_cap.py` derives roles/files from the JSON and ignores short streams; `slot_check_big2.py`
  generic. Residual in run 12: class-7 odometry frames from ES3 vanish from the ES1 capture at +95 s while the class-6
  copies and the car continue (VLAN-tagged capture to settle). **Testbed left DEPLOYED at 14:45** (gates YES, taprio ×3,
  rules ×3). Open: regenerate with veh→aeb, 3-core placement, paper figures from `runs/TBBIG2_12` (+ `_9`), BIG3 (rosbag).
- **SIMULATION EVALUATION (10-20/21, `jld_pruning/cosynth/sim/`, own README) = ours vs three baselines under ONE
  referee, judged by success rate + time only (user: Becker/Verucchi treat every hop as a computing job, Becker's
  set scheduled by our CP-SAT, Verucchi's own list scheduler, McLean/TTTech Frontiers'22 as published without JLDs).**
  `common.py` instances (testbed style, `frame_mult` = network load), `verifier.py` (validity + GCL derived from the
  schedule + 6-hp DES with class FIFOs; `fifo=False` = plain network; same-µs arrivals broken ADVERSARIALLY),
  `method_{ours,becker,verucchi,mclean}.py`, `run_sim.py --exp alpha|load|size|hops` (jsonl, `--resume`, parallel,
  `tp.CP_WORKERS`), `plot_sim.py`. Protocol: `ok` = the method's own output passes, `time` = time to it, `ok_any` =
  any self-declared solution passes. **Corrections it forced:** (1) `Generator._search` case (i) used the freshest
  upstream reach instead of the paper's "smallest value not yet chosen" → construction incomplete, α-non-monotone;
  fixed (`Generator.guaranteed`), inherited entry is a case-(iii) candidate, `order="old"|"fresh"` (keep "old");
  (2) FIFO arrival order must be STRICT (+1 µs) in `tsn_merge.order_arcs` and the CP model — ties gave referee
  backlog; (3) the Check costs 4–5 s per node on 12-task/95-frame instances (Rule-1 tables ~1e5 states) while
  CP-SAT solves in 1–2 s → `ours_table` (propagation-only pruning) / `ours_nocheck` variants, and the budget now
  bounds generation; (4) McLean receiver rule for multi-rate flows; (5) the 09-30 counterexample INSTANCE is
  feasible (D before C each period, DA = 10) — only the JLD set {(A0,B0),(C0,D0)} is not; JLD-based methods cannot
  certify it, McLean finds it. Structural finding: at α < 1 JLD-based methods (window bounds, source may start at
  release) lose to direct schedule synthesis at light load; Becker's one-JLD-per-pair heuristic is "unsuccessful"
  on most multi-rate chains with network tasks. Numbers: `sim/figures/sim_*_table.md` (never quote
  `sim_alpha_v0_old_referee.jsonl`).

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
