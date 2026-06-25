# Multi-chain (shared-task DAG) JLD vs RTAS

Extends the single-chain candidate-count study (`../singlechain/`) to the realistic
case: **several cause-effect chains over one task DAG, sharing tasks and data
edges**. One data edge can lie on many chains, so its JLD pattern choice is
constrained by *every* chain through it at once.

## Files

| file | what it does |
|---|---|
| `multichain_cases.py` | 8 hand-built DAG cases (EDGES only), **N = 5..12 tasks**, a ladder of "diamonds" (`a → {b,c} → d`) plus side branches. Each case's **`chains` = the COMPLETE set of source→sink paths** (`all_paths`, not a hand-picked subset), so the chain count is structure-determined: **2, 2, 4, 4, 5, 8, 12, 15** for N = 5..12 (e.g. three diamonds in series ⇒ 2³ = 8). Renders all 8 in one grid → `figures/multichain_dags.png`. Periods are drawn at random from a pool at count time. |
| `multichain_jld.py` | Counts candidates per case (α = 1) and draws RTAS / JLD / JLD+homogeneous → `figures/multichain_jld.png`. |
| `multichain_jld_alpha.py` | Sweeps the latency tightness α = 1.0, 0.9, 0.8, 0.7 (global-HP JLD, RTAS as the α-independent reference) → `figures/multichain_jld_alpha.png`. Uses the floor-to-1 geo-mean (same batch, count 0 → 1) so the α lines stay monotone. |

## How to run

```bash
python jld_pruning/multichain/multichain_cases.py      # validate + draw the 8 DAGs
python jld_pruning/multichain/multichain_jld.py         # count + comparison figure
python jld_pruning/multichain/multichain_jld_alpha.py   # alpha sweep figure
```

## What is counted (per case, per period pool harmonic/non-harmonic)

- **RTAS'20** — `∏` over **all** edges of the faithful per-edge arrangement count
  (eqs 11–16, from `jld_pruning_core.rtas_arrangement_count`). RTAS enumerates
  every arrangement combination regardless of the latency bounds, so the chains do
  not reduce it.
- **JLD compositional (global HP)** — per-edge MDĀ histograms over the global
  hyperperiod; a **joint branch-and-bound DP** over all edges keeps only
  combinations with `Σ_{e∈E} MDĀ(e) < L_E` for **every** chain `E`. HP-dependent.
- **JLD compositional + homogeneous** — the **SP-periodic subset** of the
  heterogeneous patterns (those that repeat every super-period, RTAS's dominance
  class). Counted on the *same* basis (consumers over the global HP, same ages) via
  `homog_edge_histogram`, so it is **guaranteed ≤ JLD compositional** for every chain
  — a homogeneous pattern is literally one of the heterogeneous patterns plus the
  repeat constraint. HP-independent in value.

`L_E(chain) = α · Σ(periods of the chain's tasks)`, α = 1.

## The joint DP (why convolution-per-chain is not enough)

A shared edge contributes its MDĀ value to the running sum of **all** chains
through it simultaneously, so the chains cannot be counted independently. The DP
state is the vector of per-chain accumulated MDĀ sums; a partial assignment is
pruned the instant any chain's sum reaches its `L_E` (it can only grow from there).
The per-edge budget `B_e = min` over chains through `e` of
`L_E − Σ_{e'≠e in that chain} MDĀ_min(e')` pre-filters each edge's histogram.

## Finding

Consistent with the single-chain result:

- **JLD + homogeneous is strictly below JLD compositional** (it is a subset) **and
  below RTAS** in both regimes — the homogeneous-restricted method generates far
  fewer candidates.
- **Global-HP heterogeneous JLD blows up for non-harmonic pools** (the HP-explosion
  artifact: `lcm` of the non-harmonic pool is large, inflating job counts) — it can
  exceed RTAS by many orders of magnitude. This is *not* a property of the method,
  only of counting the full heterogeneous space over the global HP; the homogeneous
  (RTAS-matched) count does not have it.

See the repo-root `CLAUDE.md` (`jld_pruning/` section) for the load-bearing
caveats (MDĀ is a guessed definition; verdict is setup-dependent; RTAS is
HP-independent while JLD is not).
