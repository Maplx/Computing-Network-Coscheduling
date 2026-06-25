# JLD compositional-pruning experiments

Candidate-count experiments for the **compositional-property-based JLD pruning**
(Subproblem 1 — see the section of the same name in the repo-root `CLAUDE.md`).
The question these scripts answer: **how many job-level-dependency (JLD) pattern
combinations does compositional pruning leave, vs RTAS'20's arrangement count?**

> These are research/exploration scripts, not part of the `src/` simulator.
> They only depend on `multirate_dag/` (for the faithful RTAS arrangement
> enumeration) — nothing here touches `src/` or `tsn_e2e_demo/`.

## Layout (subdirectories)

```
jld_pruning/
  jld_pruning_core.py     # shared counting engine (no experiment of its own)
  singlechain/            # ONE long chain = whole task path (clean scaling trends)
  multichain/             # several chains over a shared-task DAG, N=5..12  ← newest
  legacy/                 # older harmonic / non-harmonic / sim / WATERS probes
```

`jld_pruning_core.py` stays at the top; every script imports it (each adds the
parent dir to `sys.path` so the import works from its subdirectory).

### `jld_pruning_core.py` — shared engine

The per-edge MDĀ histogram, budget windows (slide 8–9), combination-level count
(slide 10), and `rtas_arrangement_count()` = the **real** RTAS arrangement
enumeration (activation-window overlap, eqs 11–16, handles non-harmonic).
Period-agnostic: `run(period_fn=...)`.

### `singlechain/` — SINGLE-CHAIN simplification (clean & controllable)

Models the cause-effect chain as **ONE long chain = the entire task path**
`T0 → … → T_{N-1}` (N tasks, N-1 JLD edges, **1 chain**), `L_E = α · Σ(periods)`.
A deliberate simplification (NOT the WATERS structure). Each task draws its period
independently at random from a pool (repeats allowed); short chains with `P^N ≤ REPS`
distinct realisations are **enumerated exactly** (no sampling), else sampled.

| script | figure | what it does |
|---|---|---|
| `jld_pruning_singlechain_jld.py` | `singlechain_jld.png` | JLD (global HP) vs RTAS, harmonic & non-harmonic panels. |
| `jld_pruning_singlechain_jld_homogeneous.py` | `singlechain_jld_homogeneous.png` | JLD counted **per super-period** (HP-independent, RTAS-matched) — JLD sits below RTAS. |
| `jld_pruning_singlechain_jld_combined.py` | `singlechain_jld_combined.png` | RTAS + JLD(HP) + JLD+homogeneous on one figure. |
| `jld_pruning_singlechain_jld_alpha.py` | `singlechain_jld_alpha.png` | sweeps the latency tightness α; JLD drops and crosses below RTAS as α tightens. |

### `multichain/` — SHARED-TASK DAGs (N = 5..12)

Several cause-effect chains over one DAG, **sharing tasks/edges**. See
[`multichain/README.md`](multichain/README.md). `multichain_cases.py` defines &
draws the 8 cases (`figures/multichain_dags.png`); `multichain_jld.py` counts via a
**joint branch-and-bound DP** across the overlapping chains and compares RTAS /
JLD(HP) / JLD+homogeneous (`figures/multichain_jld.png`).

### `legacy/` — older probes (kept, lower priority)

| script | what it does |
|---|---|
| `jld_pruning_harmonic.py` | HARMONIC single-chain table: N=5..15 × α on the harmonic "tent" path `{10,20,40,80}`. |
| `jld_pruning_nonharmonic.py` | Cycles a period **pool** (HP=lcm); harmonic vs non-harmonic pool table. |
| `jld_pruning_plot.py` | Line chart of `run()`: count vs N → `figures/jld_pruning_lines.png`. |
| `jld_pruning_sim.py` | Earliest probe: 3 `cpp_benchmark` ladder cases (5/6/7 tasks), per-edge breakdown. |
| `jld_pruning_waters.py` | First WATERS'15 attempt (disjoint chains, parked — see caveats below). |

## How to run

```bash
python jld_pruning/multichain/multichain_cases.py   # draw the 8 shared-task DAGs
python jld_pruning/multichain/multichain_jld.py      # multi-chain JLD vs RTAS figure
python jld_pruning/singlechain/jld_pruning_singlechain_jld_combined.py
python jld_pruning/singlechain/jld_pruning_singlechain_jld_alpha.py
python jld_pruning/legacy/jld_pruning_plot.py        # -> legacy/figures/jld_pruning_lines.png
```

## The MDĀ used (a guessed definition — confirm before trusting)

`MDĀ(e, p_e) = max over consumers reading a producer of [ d(C_j) − r(P_{i(j)}) ]`
(release-to-deadline span; impossible/None-reads contribute 0). Feasibility test
(slide 8): `r(P_i)+W < d(C_j)−W`. The user said this definition is acceptable, but
it is still an instantiation — swapping the real MDĀ shifts the numbers (not the
structure).

**Consumer classification (2026-06-24 revision, SWAPPABLE).** A consumer either
**reads** (a feasible producer exists by its **deadline**, `p_latest ≥ 0`) or is
**impossible** (`∀i: r(P_i)+W_i > d(C_j)−W_j` → reads nothing). The slides' middle
**Optional** category was dropped: gating Mandatory on "producer guaranteed done
before the consumer's *release*" made whole edges Optional at small HP (harmonic)
→ min-MDA collapsed to 0 (a bug). The gate is now feasibility at the *deadline*.
Pluggable via `jld_pruning_core.CONSUMER_POLICY` / `classify_consumer(policy=)`:
`"feasible"` (default) vs `"guaranteed"` (legacy slide behavior, kept for rollback).

## Findings so far (and the load-bearing caveats)

1. **RTAS count is a REAL enumeration now.** `rtas_arrangement_count()` calls the
   faithful repro's per-edge arrangement generation (activation-window overlap),
   so it is correct for **non-harmonic** too. (An earlier `q = max//min` *formula*
   undercounted non-harmonic — fixed.)
2. **Heterogeneous vs homogeneous is the crux.** Our JLD space is the
   *heterogeneous, order-preserving* per-consumer space (`∏ C(n_p+m_c−1, m_c)`);
   RTAS's is the *homogeneous* arrangement space (`∏ (q+1)(q+2)/2`, after the
   paper's dominance reduction). Heterogeneous is inherently far larger, so the
   compositional (latency-feasible) count can EXCEED RTAS at loose latency even
   though it only keeps certifiable combinations.
3. **Whether we beat RTAS depends on latency tightness.** Single-chain tent
   sweep: crossover near α≈0.5 (below it compositional < RTAS, advantage grows
   with N). Non-harmonic: compositional prunes the (much larger) raw space far
   harder, but the feasible α-window is narrower.
4. **Conservative bound ⇒ a certifiability cliff.** Too tight an `L_E` and the
   `Σ MDĀ < L_E` test rejects chains that may actually be feasible (false
   negatives), worse for non-harmonic.

## WATERS caveats (why group B is parked)

The real WATERS'15 (paper in `docs/papers/pdf/`) says, for cause-effect chains:
30–60 chains per system; each spans **1–3 distinct activation patterns** (70/20/10%),
2–5 runnables each; `L_E = Σ(involved distinct periods)`; no cyclic period
transitions; the multi-pattern ones are usually time-sync↔angle-sync. The current
`jld_pruning_waters.py` does NOT yet match this: (a) tasks are not shared across
chains (it's M disjoint chains, so the system total is just a product — unreal),
(b) the period pool is small and mostly harmonic. A faithful rebuild needs a
single shared task pool with chains routed through it, and a richer period pool.

## Open decision (before the WATERS rebuild)

Pick the comparison that matches the actual claim:
- **(a)** heterogeneous JLD + latency filter **vs heterogeneous RTAS** (same base) → we always win (we filter, they don't);
- **(c)** apply the homogeneous reduction to JLD too, then latency-filter → also always ≤ RTAS;
- or argue the heterogeneous space buys **more feasible job-DAGs / better schedulability**, not just count.
