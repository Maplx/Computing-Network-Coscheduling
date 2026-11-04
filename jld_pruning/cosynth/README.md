# `cosynth/` — exact JLD + schedule co-synthesis (fresh-eyes method, 09-15)

Question posed: *starting from the per-edge JLD sets, how do you actually get ONE
graph JLD that meets every chain's data-age bound AND is schedulable on the
compute units AND on the fixed-GCL TSN network?* This folder is the answer I
would give if I had never seen the counting/pruning framework, plus the
experiments that compare the two.

## 1. The idea in one paragraph

Do not enumerate graph JLDs. For every consumer job keep **one integer variable
`sigma[e][l]` = index of the producer job it reads**, with the analytic
per-consumer window as its domain. Every other quantity — job start times,
frame slots inside the GCL windows, the backward job chain of every sink job,
the data age of every chain — is a *derived* variable tied to the `sigma`s by
element and precedence constraints. A CP-SAT solver then branches on the
`sigma`s and start times with propagation; the product space that the counting
experiments fight (10^12 … 10^99 graph JLDs) is never materialised. The same
model with an objective returns the **smallest achievable maximum data age**
over all JLDs and schedules, i.e. the exact latency frontier of the instance.

## 2. Model (`cosynth.py`)

Integer time grid (ms), implicit deadlines, phase 0, one hyperperiod `hp`,
**periodic steady state**.

| block | constraint |
| --- | --- |
| jobs | `s[t][k] ∈ [kT, (k+1)T − C]`, interval `[s, s+C)`; **NoOverlap per computing unit** (non-preemptive); same-task order. Job `k<0` is the periodic copy of job `k+n` shifted by `−hp` (assumption A5). |
| reads | `sigma[e][l] ∈ window_e(l)`, order-preserving. `wrap_reads=True`: the window may reach into the previous hyperperiod (`−1, −2, …`): a consumer near `t=0` reads the value that is physically there in steady state. `wrap_reads=False` = the counting framework's one-shot model (no history, clamp at 0). |
| frames | remote edge, producer job `k`: one unit frame walking the manual route; hop start `= o_link + q_off + n·TG + ofs`, `ofs < OPEN` (inside the fixed GCL window of its queue); store-and-forward chaining; **NoOverlap of frames per directed link modulo `hp`**. `send="all"` (every producer transmits — physical implicit communication) or `"read"` (only producers that are read transmit — optional frames with presence literals). |
| precedence | `s[c][l] ≥ avail[e][sigma[e][l]]` (element), `avail` = arrival (remote) or finish (local). |
| comm | `implicit`: `s[c][l] ≤ avail[e][sigma[e][l] + 1]` — the value is not yet overwritten when the consumer starts (tie keeps the old value, = `FRESHNESS_POLICY="loose"`). `buffered`: no such constraint (A6 per-dependency delivery). |
| data age | per chain and sink job `m`: walk the backward chain through nested element constraints over the `sigma`s (periodic copies included) to the source start `src`; `DA = f(sink_m) − src` (`"sink"`) or `f(sink_{m+1}) − src` (`"next"`, periodic wrap); `DA ≤ L − 1` (strict `DA < L`). |
| objective | none (feasibility), `min_maxda`, or `min_slack` = `max_c (DA_c − L_c)` (multi-chain frontier; feasible iff optimum `≤ −1`). |

`verify()` re-checks every returned solution independently of the solver
(windows, CU overlaps, GCL windows, link overlaps mod `hp`, reads/overwrite,
data ages). Every solution reported below passed it.

Two modelling decisions that differ from the counting framework, both
deliberate:

* **Periodic steady state instead of "one HP from t = 0 with no history".** In
  the one-shot model the first consumer of a fast task after a slow remote
  producer is forced to read this hyperperiod's `P_0`, which cannot physically
  arrive in time — a t = 0 artifact that makes whole instances infeasible for
  no design reason (the same artifact the GCL tables already flagged). Under A5
  the schedule repeats, so the value in the register at `t = 0` is the previous
  hyperperiod's; the model represents it as job index `−1, −2, …` with start
  `s[k+n] − hp` and the data age is computed accordingly. `wrap_reads=False`
  reproduces the counting model exactly when a comparison needs it.
* **Computing-unit contention and the network are inside the model**, not
  ignored (the analytic ladder is compute-only and contention-free; only the
  GCL "solo" test looks at the network, and only per dependency).

## 3. Theory notes (what the experiments rest on)

* **Freshest-JLD dominance for the certificate.** Every per-edge / per-pair
  upper-bound term `d(C_j) − r(P_i)` is minimised pointwise by the freshest
  usable producer, and `p_latest(j)` is non-decreasing in `j`, so the freshest
  graph JLD minimises `Σ UB` simultaneously for every chain. Hence *some*
  graph JLD is latency-safe iff the freshest one is: the latency-safe test is
  an O(1)-candidate check, and its count is a statistic, not a search space.
* **Under implicit communication the JLD is induced, not chosen.** With
  `s[c][l] ≥ avail[sigma]` and `s[c][l] ≤ avail[sigma+1]` the `sigma`s are a
  channeling device for "the value present at start". The co-synthesis is then
  a pure scheduling problem with data-age constraints; the JLD is an output.
* **Interior pivots are not sound** (found by the ground truth, §4.1). The
  lower-bound term `Σ_seg minLB + max_seg (maxLB − minLB)` used by
  `gjld_impossible`, `count_singlechain` and the enhanced `surv` DP takes the
  pivot segment from *any* position on the chain. A pivot chain of an interior
  segment may be skipped by the downstream assignment (its consumer job is not
  in the image of the downstream `sigma`s) and then does not lower-bound any
  full chain. Restricting the pivot to the **last** segment is sound by
  construction (every sink job anchors a realised chain).

## 4. Experiments (all figures in `figures/`, per-instance data in the JSONs)

Common setup unless stated: NONHARM pool `[10,30,50,100]` (hp ≤ 300), random
placement of every task on the three ECUs of `gcl_net` (one computing unit
each, so co-located tasks contend), random queue per edge, random GCL offsets
(TG = 5, window 2), unit frames, `L = α·Σ(distinct periods)`, α = 1, sink DA
semantics, W = 1. Solver: CP-SAT (OR-Tools 9.15), 6 workers, 120 s limit.

### 4.1 Ground truth for the analytic sets (`exp_groundtruth2.py`, `fig_groundtruth.png`)

Small chains (pool `[10,20,30]`, N = 3–4, every graph JLD enumerated, one-shot
candidate space = the repo's). For every graph JLD the exact smallest achievable
max DA (`min_maxda` with `sigma` fixed) in three worlds, against the enhanced
ladder's per-gjld lower/upper terms.

| finding | evidence |
| --- | --- |
| **Dead pairs are sound and exact** in the analytic world | every dead pair has no deadline-feasible schedule; every non-dead one has (12/12, 3/3, 78/78). |
| **GCL solo test is sound** | every GCL-pruned gjld is infeasible in the full model (90/90, 60/60, 12/12, 5/5). |
| **Any-pivot lower bound is UNSOUND** | `LB_all > true optimum` for 86/330, 10/15, 489/780, 32/71 schedulable gjlds of four N=4 chains; e.g. `[100,100,10,50]`: LB 85, true optimum 44. Cause: the pivot segment's consumer job is skipped downstream (not in the image of the sink's backward chains). |
| **Last-segment pivot is sound** | 0 violations over 1,702 schedulable gjlds; mean slack 0–24 ms. |
| **UB certificate is very loose** | UB − optimum ≈ 16–75 ms on chains whose Σ(distinct periods) is 40–60. |
| **What the analytic world misses** | network adds 3–13 ms to the optimum of a gjld and kills up to 100 % of the gjlds an instance has (`[30,20,20,10]`, `[30,10,10,30]`: 174 and 15 schedulable without network, 0 with); CU contention costs 0 at W = 1. |
| **One-shot model artifact** | in those two instances the free periodic solve finds a realization immediately (reads of the previous hyperperiod), i.e. the candidate space itself, not the bounds, is what excludes every solution. |

### 4.2 Latency frontier (`exp_frontier.py`, `fig_frontier.png`)

Per chain, in α units: analytic lower frontier (min over gjlds of the LB term;
both pivot rules), exact optimum `DA*` in the analytic world (no contention, no
network) and in the full periodic model, and the latency-safe threshold (the
freshest JLD's Σ UB). N = 3–8, 8 chains each.

* The sound analytic lower frontier and the exact optimum in the *same* world
  are close (0.10–0.25 vs 0.10–0.26 mean); the any-pivot rule sits *above* the
  optimum from N = 4 on — it is not a lower bound.
* The network lifts the optimum by ≈ 0.1–0.3 α; contention (W = 1) by nothing.
* The latency-safe threshold rises from 0.66 (N = 3) to 1.9 (N = 8) while the
  true optimum stays at 0.2–0.6: **at α = 1 every chain with N ≥ 4 has a
  realization, but from N ≈ 5 the certificate cannot see any**. The safe count
  is a statement about the bound, not about the instance.
* The one-shot candidate space is infeasible for 17/48 chains (all with a fast
  consumer behind a slow remote producer); the periodic model solves all 48.

### 4.3 Scalability of the exact method (`exp_scaling.py`, `fig_scaling.png`)

N = 3–12, 10 chains per N, no size guard, periodic model.

| N | jobs | log10 raw gjlds | feasible @α=1 | feasibility time mean/max [s] | optimum proved | optimum time mean/max [s] | mean DA*/L |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | 8 | 0.8 | 9/10 | 0.08 / 0.15 | 10/10 | 0.1 / 0.2 | 0.47 |
| 6 | 60 | 14.8 | 10/10 | 2.1 / 5.0 | 10/10 | 4.1 / 11.2 | 0.56 |
| 9 | 114 | 27.7 | 10/10 | 5.6 / 16.8 | 10/10 | 15.7 / 67.6 | 0.56 |
| 12 | 152 | 44.9 | 10/10 | 10.0 / 17.7 | 10/10 | 30.1 / 66.5 | 0.65 |

Every instance the counting experiments could not even enumerate (10^45 graph
JLDs at N = 12) is solved and its optimum proved within about a minute. With
W = T/4 (`exp_scaling_t4_wrap.json`) random placement drives per-CU
utilisation above 1 from N ≈ 8, so most instances are (correctly and within
≈1 s) proved infeasible — an instance-generator artefact; a utilisation-
controlled generator is the obvious next step.

### 4.4 Constructive baselines vs exact (`exp_heuristic.py`, `fig_heuristic.png`)

Same chains as 4.3. Baselines = data-aware non-preemptive EDF per CU + greedy
frame placement into the fixed GCL windows (the Layer-1 recipe of `src/`),
with three JLD rules: `latest-release` (the `dependency_builder` rule),
`freshest` (analytic `p_latest`), `induced` (implicit communication, consumer
starts at release, JLD is an output).

| N | latest-release meets L | freshest | induced | exact | DA of induced / DA* |
| --- | --- | --- | --- | --- | --- |
| 3 | 7/10 | 4/10 | 6/10 | 9/10 | 2.8× |
| 5 | 4/10 | 1/10 | 5/10 | 10/10 | 4.1× |
| 7 | 1/10 | 0/10 | 0/10 | 10/10 | 3.5× |
| 8–12 | 0/10 | 0/10 | 0/10 | 10/10 | 3.3–4.5× |

The induced-JLD EDF schedule is always deadline-feasible but its data age is
3–4.5× the optimum; the two "choose-then-schedule" rules stop being feasible
from N ≈ 6. From N = 8 on, **no baseline meets α = 1 on any chain while the
exact co-synthesis meets it on all of them** — the DA bound is only reachable
by deciding reads, start times and frame slots together.

### 4.5 DAG scale (`exp_dag.py`, `exp_scalable.py`, `fig_dag.png`)

Layered multi-chain DAGs (`dag.py`): widths `(3,4,4,3)` … `(6,8,8,6)`, every
source→sink path is a chain (capped at 60), `L_c = Σ(distinct periods on c)`,
random placement on the three ECUs, α = 1.

**Method comparison** (`exp_scalable_br.json`, buffered / read-only frames =
the repo's frame convention, propagation DA encoding, 3 instances per shape):

| shape | tasks | jobs | chains | monolithic | + warm start | + GCL domain pruning | two-phase (relaxed net → fix σ) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (3,4,4,3) | 14 | 136–202 | 16–34 | 1–7 s | 1–6 s | 1–7 s | 1–11 s |
| (4,5,5,4) | 18 | 216–237 | 50–60 | 4–16 s | 3–14 s | 3–20 s | 7–24 s |
| (4,5,5,5,4) | 23 | 213–318 | 60 | 7–9 s | 7–9 s | 6–9 s | 5–21 s |
| (5,6,6,5) | 22 | 200–246 | 53–60 | 6–11 s | 7–10 s | 7–9 s | 11–15 s |
| (6,6,6,6,6) | 30 | 337–386 | 60 | 10–20 s | 10–31 s | 10–37 s | 20–32 s |
| (6,8,8,6) | 28 | 319–399 | 60 | 16–17 s | 12–23 s | 11–28 s | 8–49 s |

All 18 instances are *decided* (13 feasible with a verified schedule, 5 proved
infeasible) by every variant within 49 s; the monolithic model is never beaten
by more than noise. Warm starts from the induced-JLD EDF schedule, analytic
domain pruning and the two-phase decomposition are **not needed** at this
scale — the propagation encoding (§2) plus CP-SAT's own LNS do the work. (The
first DAG probe with the index encoding and `send="all"` looked much harder:
several `UNKNOWN`s at 120 s. Those instances were **link over-capacity** —
e.g. 126 frames per hyperperiod on `sw03→RS/q4` against 120 GCL slots — which
NoOverlap-mod-hp cannot prove but a one-line counting precheck decides
instantly. That precheck is now a redundant constraint of the model.)

`exp_dag_w1.json` (implicit / send-all, index encoding, 40 instances, shapes
up to (5,6,6,5)) shows the same picture for feasibility: all 40 decided in
≤ 72 s (27 feasible, 13 infeasible, of which 6 are link over-capacity — the
precheck catches those without a solver call). The `min_slack` *optimisation*
is harder: 24 proved optimal, 9 with a gap, 7 without any solution at 120 s
(all 7 among the infeasible instances, where the optimiser must search above
the bound). The frontier of a DAG is harder than its feasibility.

## 5. What I would put in the paper

1. **Problem.** Given a multi-rate task DAG with cause-effect chains and data-age
   bounds, a task→computing-unit mapping, manual routes and a fixed GCL, find a
   graph JLD together with a periodic time-triggered schedule (job starts,
   frame slots) such that every job meets its deadline, every frame sits in a
   gate window of its queue with no two frames on a link at once, every
   consumer reads the assigned producer's value, and every chain's maximum
   data age is below its bound. Optionally minimise the worst data-age slack.
2. **Method.** JLD-as-variable CP model (§2) with source-start propagation for
   the data age, periodic copies for the hyperperiod boundary, implicit- or
   buffered-communication semantics as a switch, and sound analytic
   pre-checks (link capacity; per-dependency GCL reachability; dead pairs) as
   redundant constraints / certificates. Exact: returns a verified realization
   or a proof of infeasibility or the exact latency frontier.
3. **What the analytic (compositional) layer is for.** Not for enumerating and
   counting candidates — the solver never enumerates — but for (a) *soundness
   ground truth*: the exact model exposed that the any-pivot lower bound is
   unsound and that dead pairs / GCL tests are exact; (b) *cheap certificates*
   where CP-SAT is weak (over-capacity links, empty read windows); (c) *the
   latency-safe certificate* as an O(1) check on the freshest JLD.
4. **Evidence.** §4.1 soundness + tightness of every analytic test against the
   exact optimum per graph JLD; §4.2 the frontier: sound analytic lower bound
   ≈ exact optimum in its own world, network adds 0.1–0.3 α, the certificate
   lives 0.5–1.5 α above the optimum; §4.3 seconds-to-a-minute solves on
   chains whose candidate space is 10^45; §4.4 no constructive baseline meets
   α = 1 beyond N = 7 while the exact method meets it on 100 %; §4.5 DAGs with
   30 tasks / 400 jobs / 60 chains decided in ≤ 40 s.
5. **Open / next.** Utilisation-controlled generators (the W = T/4 runs
   overload CUs by construction); WATERS-size systems (hundreds of tasks) —
   there decomposition by ECU or by chain group will matter, and the capacity
   / reachability prechecks become the pruning layer; the `"next"` DA
   semantics and MRT = MDA if the AUTOSAR reading of the bound is required;
   frame sizes > 1 slot and per-queue GCL windows of different widths are
   straightforward extensions of the frame block.

## 6. The theory layer (`THEORY.md`, `dacalc.py`, `exp_theory.py`, `fig_theory.png`)

Added after the user asked for a theory that carries the paper rather than the
solver. Five theorems, all validated against CP-SAT on every graph JLD of small
chains (details and proofs in `THEORY.md`):

| theorem | statement | validation |
| --- | --- | --- |
| T1 difference-constraint form | realizations of a graph JLD with age bound `D` = solutions of a monotone system `x_j ≥ φ(x_i)`; lattice with ASAP / ALAP extremes; GCL = monotone map | 1,497 gjlds (no net) and 624 gjlds (GCL, no contention): 0 mismatches vs CP-SAT; 0.6 ms vs 12 ms per gjld |
| T2 max cycle ratio | `D*(g)` = max over cycles of (fixed weight)/(#age edges); compositional bounds = ratios of cycles confined to one segment; interior pivots have no age edge (the unsound term) | same battery; critical cycle had one age edge in every case |
| T3 induced dominance | the "latest available" reads of any schedule dominate every JLD that schedule realizes; JLD is an output in TT settings | proof |
| T4 exact partial evaluation | suffix relaxations + prefix constant are admissible, monotone in `w`, exact at `w = N−1`; sink-to-source B&B | B&B optimum = CP-SAT 36/36; nodes 286 vs 7.6e3 raw at N = 8 (geo-mean), 9e4 vs 7e10 worst |
| T5 exact certificate | worst-case age of a graph JLD over all deadline-feasible realizations = longest path in the graph without age edges; tight | 587 gjlds, 0 mismatches vs per-sink CP maximisation; 0.16 ms per gjld |

Numbers (`exp_theory.json`, 6 chains per N, NONHARM pool, no contention,
network ignored, all values in α units = fraction of Σ distinct periods):

| N | LB slack: comp. edge / comp. pair / suffix w=2 / w=3 | UB: comp. pair − D* | exact `D^max − D*` | comp. certificate slack | certified @ α=1: comp. / exact / feasible gjlds |
| --- | --- | --- | --- | --- | --- |
| 3 | 0.16 / 0.00 / 0.00 / – | 0.42 | 0.42 | 0.00 | 144 / 144 / 939 |
| 4 | 0.16 / 0.16 / 0.08 / 0.00 | 1.25 | 0.50 | 0.75 | 5 / 202 / 3522 |
| 5 | 0.34 / 0.16 / 0.16 / 0.04 | 1.23 | 0.49 | 0.74 | 107 / 322 / 2256 |
| 6 | 0.17 / 0.15 / 0.13 / 0.08 | 1.95 | 0.58 | 1.37 | 0 / 48 / 1128 |
| 7 | 0.26 / 0.13 / 0.14 / 0.07 | 1.88 | 0.37 | 1.52 | 0 / 326 / 2024 |
| 8 | 0.28 / 0.26 / 0.20 / 0.14 | 2.16 | 0.28 | 1.88 | 0 / 2040 / 2374 |

Reading: the exact interval `[D*, D^max]` of a graph JLD is 0.3–0.6 α wide and
does not grow with N; the compositional certificate's slack above `D^max`
grows from 0 to 1.9 α, which is why it certifies nothing at α = 1 from N = 6
while the exact certificate certifies 86 % of the feasible graph JLDs at N = 8.
On the lower side, the suffix hierarchy is never looser than the compositional
bounds and the sink-to-source branch-and-bound reaches the CP-SAT optimum on
every chain. Cost: one Bellman–Ford pass per bound (sub-millisecond), no
enumeration of schedules.
