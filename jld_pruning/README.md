# `jld_pruning/` — pruning the job-level-dependency candidate space

Given a task chain (periods, WCETs) and a data-age bound `L`, how many **graph JLDs**
(one producer→consumer assignment per edge, i.e. one candidate job DAG) can be ruled
in or out *before* any schedule exists? These scripts answer that empirically.

Two verdicts per candidate, both schedule-independent:

| verdict | meaning |
| --- | --- |
| **latency-safe** | *schedulable ⇒ every chain meets its bound.* Does **not** claim the candidate is schedulable. |
| **latency-possible** | cannot be proven to violate any bound. A **superset** of latency-safe; the rest still needs a schedule + exact check. |

Convention everywhere: `L = α · Σ(task periods)`, α = 1 unless stated.

## Core algorithms (top level)

| file | what it is |
| --- | --- |
| `ejld_core.py` | The framework. Per-edge JLD sets (order-preserving, timing-feasible, **local-edge freshness floor**), the three schedule-independent DA quantities per ejld (`DA_max^UB`, `DA_max^LB`, `DA_min^LB`), per-ejld junction bounds, the graph-level *impossible*/*certified* tests, and `edge_triple_histogram` — a DP twin that produces an edge's histogram **without enumerating** its (astronomically many) ejlds. |
| `ejld_pair.py` | **Pair-level exact bounds.** Two adjacent edges fix a concrete 3-job chain, so EF/LS can be propagated directly — no junction slack inside the segment. Also `pair_feasible`, which finds **dead pairs**: combinations where the chained waits already miss a deadline, so *no* schedule exists. Strictly the tightest test here. |
| `ejld_pair_hist.py` | DP twin of the above: a 2-edge segment's histograms over the **full** pair space without enumerating it. Verified bucket-identical to explicit enumeration on a 72-case battery. Raises `StateExplosion` past `MAX_STATES`. |
| `ejld_conditioned.py` | Set-level ejld deletion at near-pair tightness without enumerating partners: a bottleneck (min-max) DP over the partner's read positions. The scalable form for huge non-harmonic sets. |
| `gcl_net.py`, `topo.txt` | Fixed-GCL network model (ring of 4 switches, 3 ECUs, manual routes, per-port gate windows). `arrival`/`next_start` give the **best-case** multi-hop arrival; an arrival already past the consumer's latest start is a proof that the dependency cannot be served. |
| `jld_pruning_core.py` | The RTAS'20 baseline count (`rtas_arrangement_count`, paper eqs 11–16) plus the older MDĀ-histogram engine that the EJLD framework superseded. |

`FRESHNESS_POLICY` / `DataEdge.local` gate the freshness floor: it holds only on
**local** (same-ECU) edges, where the producer's value dies when the next producer
job writes. On a remote edge the consumer's copy is refreshed on frame arrival, so
the overwrite instant carries an unknown network delay — build those with
`local=False`.

## Experiments

| file | question | output |
| --- | --- | --- |
| `singlechain/singlechain_enhanced_n5_10.py` | **The main experiment.** Enhanced ladder (2-edge segments + dead pairs + junction-aware constants) on N=5..12, both pools, α=1. | `singlechain/figures/singlechain_enhanced_n5_10{,_table}.png` + per-chain JSON (`--replot` re-renders in seconds) |
| `singlechain/singlechain_enhanced_nh_noguard.py` | Same, but **unbiased**: no size guard, no redraws; chains the prototype cannot compute are reported, never replaced. | `..._nh_noguard{,_table}.png` + JSON |
| `singlechain/jld_pruning_singlechain_jld.py` | The JLD-vs-RTAS candidate-count baseline; also owns the shared pools/seed (`HARM`, `NONHARM`, `SEED`). | `singlechain_jld.png` |
| `singlechain/gcl_enh_table.py` | GCL test alone vs enhanced vs both, N=3..8 (also sweeps GCL configs and placements). | `gcl_enh_table_{1,2}.png` |
| `singlechain/gcl_only_table.py` | GCL test alone across GCL configs, every column on identical chains. | `gcl_only_table.png` |

## `paper45/` — clean-room implementation of the paper's Sections 3–5

Implements the draft's equations by number, independently of `ejld_core`.

| file | what |
| --- | --- |
| `paper45_core.py` | eq 3 LS, eq 5 DA_UB, eqs 6–8 DA_LB (incl. periodic wrap), Sec-4 summaries (eqs 9–10) + Step A (eq 11), Sec-5 job-correspondence recursions (eqs 13–18), and the junction-aware variants. |
| `verify_paper45.py` | The trust anchor: paper anchors, cross-check against `ejld_core` (sets and per-consumer rows identical), Theorem 5/6 invariants over full graph-JLD spaces, Step-A soundness, and the measured slack of Sec-5 vs the exact pair bounds. |
| `sec4j_singlechain.py`, `sec5j_singlechain.py` | Section 4 / Section 5 (both **+junction**) run on the *identical* chains as the main enhanced experiment, in the same table/figure format, so the two can be read cell by cell. |
| `compare_multichain_short.py` | Many short chains over a shared-task DAG — the regime where Section 5's job correspondence actually pays off. |

`paper45_core.FRESHNESS_POLICY` defaults to `"off"` so this package stays faithful
to the paper; `verify_paper45.py` forces both modules to `"off"`.

## Headline findings

- On long single chains at α=1 the whole summary/correspondence family (Sec 4, 4+junc,
  5, 5+junc) classifies **nothing** — possible/raw 100 %, safe 0 — while the enhanced
  pair ladder on the *same chains* reaches possible/raw 65 %→31 % with latency-safe
  candidates on 100 % of chains. Only pair-level segments break through.
- Method ordering: `Sec4 < {Sec5, Sec4+junc} < Sec5+junc < enhanced pair ladder`.
- Per-edge *impossibility* pruning is structurally dead: the LB-side junction slack
  `2·Σ_junc T` does not shrink with α while the provable age of any ejld caps at ~HP.
  The fix is coarser segmentation, which is what the pair ladder does.
- Dead pairs (no schedule exists at all) account for ~49–66 % of the raw space and are
  invisible to every per-edge test.
- The fixed-GCL network test prunes broadly on its own (grows with N) and overlaps
  heavily with the latency tests; their union adds only ~10–20 points.

Full reasoning, numbers and caveats live in the `jld_pruning/` section of the
repo-root [`CLAUDE.md`](../CLAUDE.md) — read it before trusting any single figure,
because most verdicts are setup-dependent.
