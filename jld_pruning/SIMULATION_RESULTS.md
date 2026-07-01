# Compositional-property JLD pruning — simulation results

This file records the candidate-count simulation for the **compositional-property-based
JLD pruning** method, and how its candidate count compares to **RTAS'20**'s arrangement
count. All numbers below are produced by the scripts in `jld_pruning/` (single-chain in
`singlechain/`, shared-task DAGs in `multichain/`). Figures referenced live in each
subdir's `figures/`.

---

## 1. What is being measured

A **JLD pattern** assigns, per data edge `τp → τc`, which producer job each consumer job
reads. One pattern per edge = one **pattern combination** = one candidate job-level DAG.
The raw space is `∏_edges (per-edge pattern count)` — exponential.

**Compositional pruning** keeps only combinations certifiable under the cause-effect-chain
latency bound, using `MDA(chain) ≤ Σ_{e∈E} MDĀ(e)` (compositional property) where the
per-edge worst-case data age is
```
MDĀ(e) = max over consumers reading a producer of [ deadline(consumer) − release(producer) ].
```
A consumer reads the freshest producer feasible by its **deadline** (`r(P)+W < d(C)−W`,
W=1); with all tasks at phase 0 there are no infeasible ("impossible") consumers (every
consumer can read at least the t=0 producer). The chain latency bound is
`L_E = α · Σ(periods of the chain's tasks)`, default α = 1.

**Counts compared (per period pool harmonic / non-harmonic; geo-mean over random
period assignments):**

| count | rule | meaning |
|---|---|---|
| **RTAS'20** | `∏_edges` faithful per-edge arrangement count (eqs 11–16) | all arrangements, **no** latency filter; HP-independent |
| **JLD compositional (sufficient / worst-case)** | keep if `Σ_{e∈E} MDĀ(e) < L_E` for all chains | **guaranteed-feasible** subset; over-prunes; counted over the global HP (heterogeneous) |
| **JLD + homogeneous** | same, restricted to the SP-periodic (RTAS-matched) patterns | HP-independent; **guaranteed ≤** JLD compositional (it is a subset) |
| **JLD necessary (best-case)** | keep if `max_{e∈E} MDĀ(e) < L_E` for all chains | **possibly-feasible** superset (`MDA ≥ max single edge`); prunes only the definitely-infeasible |

Ordering that always holds: **sufficient ≤ JLD+homog ≤ ... ≤ true feasible ≤ necessary**,
and RTAS is a separate (homogeneous, unfiltered) baseline.

---

## 2. Single long chain  (`singlechain/`, one path = one chain, N = 2..14 tasks)

Pools: harmonic `{5,10,20,40}` (lcm always = 40, HP bounded) · non-harmonic
`{5,10,15,20,50}` (lcm up to 300, HP grows with N). Geo-mean over 1000 random chains/N.

### 2a. JLD compositional (global HP) vs RTAS — `singlechain_jld.png`

```
 HARMONIC                          NON-HARMONIC
 N    RTAS        JLD(HP)          N    RTAS        JLD(HP)
 2    8.2e0       1.5e0            2    2.5e1       2.4e0
 5    4.2e3       1.3e1            5    5.2e5       2.9e4
 8    2.6e6       1.2e2            8    5.9e9       1.8e10
12    9.9e9       4.6e2           12    2.3e15      8.5e16   <- JLD(HP) > RTAS
```
- **Harmonic:** JLD(HP) stays small (HP fixed at 40 ⇒ few job instances) → JLD ≪ RTAS.
- **Non-harmonic:** HP grows with N (30→300) ⇒ the heterogeneous JLD space explodes ⇒
  JLD(HP) overtakes RTAS. This is an **HP artifact** (RTAS is HP-independent; the global-HP
  heterogeneous JLD is HP-dependent), NOT the method failing.

### 2b. JLD + homogeneous (per-SP, fair basis) vs RTAS — `singlechain_jld_homogeneous.png`

On the RTAS-matched (HP-independent) basis, **JLD + homogeneous sits BELOW RTAS in both
regimes** (most decisively non-harmonic). This is the fair comparison.

### 2c. Latency tightness sweep — `singlechain_jld_alpha.png`

α = 1.0, 0.8, 0.6, 0.4. Candidate count drops monotonically as α tightens (lines plotted
with infeasible chains floored to 1, so smaller α never sits above larger α). A chain keeps
≥1 certifiable combination iff `α > k`, where `k = Σ MDĀ_min / Σperiod` (the critical
tightness). Measured `k`: harmonic ≈ 0.15→0.33, non-harmonic ≈ 0.59→0.92 (rises with N).

---

## 3. Shared-task DAGs  (`multichain/`, N = 5..12, several chains over one DAG)

8 hand-built DAG cases (a ladder of "diamonds" + side branches). Each case's chains are
the **complete set of source→sink paths** (not a hand-picked subset): chain counts =
**2, 2, 4, 4, 5, 8, 12, 15** for N = 5..12 (e.g. three diamonds in series ⇒ 2³ = 8). See
`multichain_dags.png` for the structures. Pools: harmonic `{10,20,40}`, non-harmonic
`{10,15,20,50}`. A shared edge constrains every chain through it, so the count uses a
**joint branch-and-bound DP** (state = each chain's accumulated MDĀ; prune when any chain
hits its `L_E`). Geo-mean over 1000 random period assignments/case.

### 3a. RTAS vs JLD vs JLD+homogeneous (α = 1) — `multichain_jld.png`

```
 HARMONIC                                   NON-HARMONIC
 N   RTAS      JLD(HP)   JLD+homog          N   RTAS      JLD(HP)   JLD+homog
 5   6.8e3     6.0       3.7                5   7.1e7     9.6e5     4.4e1
 8   8.2e6     2.2e1     8.1                8   8.7e13    1.0e11    1.9e2
10   1.4e9     2.8e1     1.1e1             10   8.3e18    1.9e13    4.2e2
12   4.6e10    2.3e1     9.0               12   7.4e21    6.6e14    7.2e2
```
- **RTAS is chain-count-independent** (a per-edge product) — unchanged by the chain set.
- **JLD + homogeneous sits well below RTAS in both regimes** (harmonic ~9 vs 4.6e10;
  non-harmonic ~7e2 vs 7.4e21).
- The global-HP JLD blows up for non-harmonic (same HP artifact as single-chain).

### 3b. Latency tightness sweep — `multichain_jld_alpha.png`

α = 1.0, 0.9, 0.8, 0.7, global-HP JLD vs α-independent RTAS, floor-to-1 geo-mean
(monotone in α). Harmonic JLD collapses to ~1 by α = 0.7; non-harmonic α = 1 stays high,
each 0.1 tightening drops it sharply.

---

## 4. How conservative is the worst-case filter?  (best-case vs worst-case)

`*_bestcase.py` compares the **sufficient** (worst-case, `Σ MDĀ < L_E`, the method we use)
against the **necessary** (best-case, `max MDĀ < L_E`, prune only the definitely-
infeasible). The gap = candidates that **might be latency-feasible but the worst-case
filter prunes**. → `singlechain_jld_bestcase.png`, `multichain_jld_bestcase.png`.

```
                gap = necessary / sufficient (geo-mean)
                HARMONIC            NON-HARMONIC
single  N=12:    3.4e6               ~1e86
single  N=14:    ~1e8                ~1e110
multi   N=12:    2.1e4               ~1e80
```
- The worst-case compositional bound is **very loose** (over-prunes massively), far more so
  for non-harmonic.
- **Caveat:** for non-harmonic the necessary count ≈ the raw heterogeneous space (1e94+),
  because `max_e MDĀ(e) < L_E` barely filters when `L_E = Σ(all periods)` dwarfs any single
  edge's age. So the truly-feasible count lies in a huge band between sufficient and
  necessary; the necessary line's magnitude is inflated by the same global-HP explosion.

---

## 5. Load-bearing findings & caveats

1. **RTAS is HP-independent; the heterogeneous (global-HP) JLD count is HP-dependent.**
   Harmonic pools have a small bounded HP (lcm = max period) → JLD stays small; non-harmonic
   HP grows → the heterogeneous JLD explodes. Comparing heterogeneous-global-HP JLD to
   homogeneous RTAS is apples-to-oranges.
2. **The fair comparison is JLD + homogeneous vs RTAS** (both HP-independent, same dominance
   class). There JLD wins (fewer candidates) in both regimes. Homogeneous is a strict subset
   of the heterogeneous JLD, so `JLD+homog ≤ JLD` always.
3. **The pruning is correct but conservative.** `Σ MDĀ < L_E` is *sufficient* (it never
   certifies an infeasible chain) but not necessary — it discards some truly-feasible
   candidates (Section 4). It also depends on the (guessed) MDĀ definition.
4. **Aggregation matters.** The non-harmonic global-HP count is extremely heavy-tailed (one
   period assignment can give 1 candidate, another 1e60+), so the **geometric mean** is
   noisy / non-monotone across N (a sampling artifact, not a real trend). The **median** or
   the **homogeneous basis** are the robust alternatives.
5. **Whether JLD beats RTAS is setup-dependent** (period pool, HP, how tight L_E is). Do not
   claim a blanket "JLD wins": on the fair (homogeneous) basis it does; on the global-HP
   heterogeneous basis it loses for non-harmonic.

---

## 6. Reproduce

```bash
# single chain
python jld_pruning/singlechain/jld_pruning_singlechain_jld.py             # JLD(HP) vs RTAS
python jld_pruning/singlechain/jld_pruning_singlechain_jld_homogeneous.py # JLD+homog vs RTAS (fair)
python jld_pruning/singlechain/jld_pruning_singlechain_jld_alpha.py       # alpha sweep
python jld_pruning/singlechain/jld_pruning_singlechain_jld_bestcase.py    # best vs worst case

# shared-task DAGs
python jld_pruning/multichain/multichain_cases.py        # draw the 8 DAGs
python jld_pruning/multichain/multichain_jld.py          # RTAS / JLD / JLD+homog
python jld_pruning/multichain/multichain_jld_alpha.py    # alpha sweep
python jld_pruning/multichain/multichain_jld_bestcase.py # best vs worst case
```

Numbers above are α = 1, geo-mean over 1000 random assignments, with the default
feasibility-gated consumer policy (`jld_pruning_core.CONSUMER_POLICY = "feasible"`). See the
repo-root `CLAUDE.md` (`jld_pruning/` section) for the full method derivation and the
session-level caveats.
