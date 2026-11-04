# Simulation evaluation: our method vs. three baselines

Question (user, 10-20): on random instances of the compute + TSN co-scheduling problem, how often does each
method find a schedule that is feasible on TSN and meets every chain's data-age bound, and how long does it
take?  Two metrics only: **success rate** and **time**.  Everything is judged by one common referee.

Files: `common.py` (model, random instances, schedule convention), `verifier.py` (the referee),
`method_ours.py`, `method_becker.py`, `method_verucchi.py`, `method_mclean.py` (the four methods),
`run_sim.py` (experiment runner, restartable, parallel), `plot_sim.py` (figures + tables),
`validate.py` / `validate_fifo.py` / `calib.py` (checks and calibration).  Results in `figures/`.

## 1. Model (shared by every method)

* Platform: end stations on a line of TSN switches, 3 cores per ES, one directed link per direction,
  1 Gbit/s, store-and-forward with 2 µs switch processing per hop (part of the per-hop `length`), two traffic
  classes (PCP 7 and 6; a flow's class = its consumer task's class), one FIFO queue per class on every switch
  port, 802.1Qbv gates per class.  The end station launches each frame at its scheduled instant (host-side
  shaper), the paper's model of the ECU.
* Workload: periodic tasks with periods from {10, 20, 50, 100} ms (hyperperiod 100 ms), WCET = period × U(1 %,
  6 %) on a 50 µs grid, placed on a random ES and core (several tasks per core), implicit deadlines,
  non-preemptive jobs.  Data edges from a random acyclic task graph: an edge between two ES is a **flow** (one
  frame per producer job, message size from the ten sizes measured on the testbed, route along the switch line),
  an edge inside an ES is a **local** edge (shared register).  Cause-effect chains are random forward paths of
  3–6 tasks that visit at least two ES; **L = α · Σ (distinct periods on the chain)** (the WATERS convention).
* Schedule (the output of every method): one start time per job and per hop of every frame within one
  hyperperiod; the schedule repeats.
* Data age of a sink job = its finish − the start of the source job whose data it (transitively) consumed;
  reads are **induced**: a job reads the latest data that has actually arrived before it starts.

## 2. The referee (`verifier.verify_schedule`)

1. validity: every job inside its period, no overlap on any core or link, hops in route order with
   store-and-forward, first hop not before the producer finishes;
2. the GCL is derived from the schedule (per port and class the gate is open during the union of the
   scheduled slots);
3. the schedule is executed by a discrete-event simulation over 6 hyperperiods: frames are published when the
   producer finishes, launched on the host link at the scheduled instant, and at every switch port enter the
   FIFO of their class; the port transmits the head of the highest class whose gate is open and stays open
   until the frame would end (guard band); frames of one class never overtake;
4. success = valid + every frame delivered within a hyperperiod of its release (no growing backlog) + every
   sink's data age (steady state, last simulated hyperperiod) ≤ L.

`fifo=False` executes the same schedule on an idealised network where every port sends every frame in its own
slot in the planned order (what a method that ignores queues assumes).  `validate_fifo.py` checks the referee
on the 09-30 counterexample (plain-network schedule accepted with `fifo=False`, rejected with `fifo=True`;
every method fails on that instance; our Check rejects the JLD set).

## 3. Methods and protocol

Every method gets the same instance, the same budget per run (60 s) and returns its **own output** (the
schedule it would hand to the integrator); `ok` = the referee accepts it, `time` = the time to produce it.
In addition `ok_any` = some self-declared solution found within the budget is accepted (the most generous
reading of a method that keeps searching after its first answer).

| method | what runs | own output |
|---|---|---|
| **ours** | Generate (minimal DA-guaranteed JLD sets with the Check, Rules 1–2, lazily) → CP-SAT schedule of the set (feasibility only, FIFO modelled) → referee; stops at the first set whose schedule passes | the first accepted schedule |
| **Becker'16-net** | Becker et al. RTCSA'16 JLD synthesis (Alg. 1–3, one JLD per task pair, chains longest first) on the task set where **every flow is a task** with the producer's period and WCET = Σ hop lengths, fixed 1:1 to its producer; the JLD set → the same CP-SAT → referee | the schedule of the synthesized set; "unsuccessful" = no output |
| **Verucchi'20-net** | Verucchi et al. RTAS'20 single-rate DAG generation on the task set where **every hop is a task** (producer's period, WCET = hop length, fixed precedence producer → hop1 → … → hopn), arrangement enumeration, cycle / longest-path / data-age / list-scheduling (Alg. 2, LFT order, given mapping) pruning, min-latency selection | the list schedule of the selected DAG (a plain-network schedule) |
| **McLean'22** | McLean et al. Frontiers'22 SA over offsets and local deadlines (mapping fixed), LS for flows + communicating tasks (ASAP, eq. 6, Alg. 2 blocking, backtracking), non-preemptive EDF for the rest, cost eqs. 2–5; **no JLDs** | the first solution satisfying its own constraints (the paper's "return once feasible" mode) |

These four are the comparison; `plot_sim.py` plots exactly them.  The jsonl files also hold three DIAGNOSTIC
variants that are not part of the comparison (plot them with `--methods`): `ours_table` / `ours_nocheck` (our
method with table-only pruning / no pruning, to measure what the Check costs and buys) and `mclean_iso` (McLean
with Craciunas'16 frame isolation added, to see whether the published method's FIFO failures under load are
repairable).  See section 5b.

Adaptations that the setting forced (documented in each file's docstring): Becker's and Verucchi's network
tasks follow the user's rule "every hop is a computing job"; Verucchi's Algorithm 2 runs with the given
mapping (a ready job runs on its own core/link); his candidate space is sampled uniformly within the budget
when it exceeds 20 000 combinations; McLean's SwapTasks move is disabled (mapping given), its EDF is
non-preemptive (our jobs are), its chain latency is the data age the referee uses, and its receiver of a
multi-rate flow reads the latest-released producer's frame.

Our CP-SAT model is feasibility-only (a DA-guaranteed set meets the bounds under every feasible schedule) with
FIFO booleans per coupled frame pair; the frame ahead must enter the first shared queue strictly earlier (≥ 1 µs).

## 4. Experiments (`run_sim.py`, 20 instances per point, 60 s budget per run, CP-SAT ≤ 20 s, 6 parallel workers)

| experiment | varied | fixed |
|---|---|---|
| alpha | α ∈ {2.0, 1.5, 1.2, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5}, the SAME 20 instances at every α | 12 tasks, 4 chains, 3 ES, 4 switches, message size × 1 (max link load ≈ 1 %) |
| load | message size × 1, 4, 16, 32 (max link load 1 %, 5 %, 23 %, 32 %) | 16 tasks, 5 chains, α = 1 |
| size | 8, 12, 16, 24, 32 tasks (chains = tasks/3; 27 → 101 frames per hyperperiod) | α = 1, size × 1 |
| hops | 2, 4, 8 switches on the line | 12 tasks, 4 chains, α = 1 |

Seven load instances (1 at × 16, 6 at × 32) are infeasible by construction (a message's route time reaches or
exceeds its producer's period); every method fails on them and they count as failures.

## 5. Results (`figures/sim_<exp>.png`, `figures/sim_<exp>_table.md`; "any" = some self-declared solution passes)

**alpha** (success % of the method's own output; median time of successful runs in s):

| α | ours | Becker'16 | Verucchi'20 (any) | McLean'22 | any method |
|---|---|---|---|---|---|
| 2.0 | 100 / 0.4 | 30 / 0.3 | 75 (100) / 60 | 100 / 0.00 | 20/20 |
| 1.5 | 100 / 0.8 | 10 / 0.2 | 85 (100) / 60 | 100 / 0.00 | 20/20 |
| 1.2 | 95 / 0.7 | 0 | 65 (85) / 60 | 95 (100) / 0.00 | 20/20 |
| 1.0 | 95 / 0.8 | 5 / 0.2 | 55 (70) / 60 | 95 / 0.00 | 19/20 |
| 0.9 | 75 / 1.1 | 0 | 20 (30) / 60 | 85 / 0.00 | 18/20 |
| 0.8 | 45 / 0.8 | 5 / 0.4 | 5 (20) / 60 | 80 / 0.1 | 16/20 |
| 0.7 | 25 / 2.5 | 0 | 0 (5) | 65 / 0.1 | 13/20 |
| 0.6 | 10 / 1.9 | 0 | 0 (5) | 40 / 0.1 | 8/20 |
| 0.5 | 5 / 1.1 | 0 | 0 | 20 / 0.1 | 4/20 |

**load** (16 tasks, α = 1, message size × 1 / 4 / 16 / 32): ours 70 / 70 / 65 / 50 %, McLean 100 / 85 / 75 / 30 %,
Verucchi 35 / 15 / 20 / 10 % (any 60 / 30 / 30 / 15), Becker 0 / 10 / 5 / 5 %, any method 20 / 20 / 17 / 12 of 20.
At × 32 ours is the best method; McLean loses 7 instances to the FIFO (its first valid schedule is rejected for
queue backlog).

**size** (α = 1, 8 / 12 / 16 / 24 / 32 tasks): ours 95 / 90 / 70 / 10 / 10 %, McLean 100 / 100 / 95 / 90 / 90 %,
Verucchi 70 / 75 / 20 / 0 / 0 %, Becker 20 / 5 / 5 / 0 / 0 %.  From 24 tasks our generation does not finish within
60 s (all 36 failures at 24/32 tasks are "budget exhausted during generation"; the Check's Rule-1 tables alone
take minutes per node at 32 tasks, mean wall time 198 s).

**hops** (2 / 4 / 8 switches): ours 85 / 90 / 90 %, McLean 100 / 100 / 95 %, Verucchi 50 / 75 / 75 %, Becker 10 / 5 /
30 %.  The number of switches does not matter at this load.

**What the numbers say.**
1. At α ≥ 1 (the WATERS bound and looser) and light load, ours and McLean both solve ≈ 95–100 % in well under a
   second; Verucchi-net solves 55–85 % but always needs the full budget and 15–25 % of its selected schedules
   are FIFO-infeasible; Becker-net is "unsuccessful" on 70–100 % of the instances (one JLD per task pair and
   the network tasks consume the pairs).
2. At α < 1 every JLD-based method (ours, Becker, Verucchi) falls off faster than McLean: a JLD set guarantees
   the bound for EVERY schedule, so it must assume the source starts at its release and the sink finishes at
   its deadline, while a single time-triggered schedule can place the source late (the counterexample instance
   in `validate_fifo.py` shows the mechanism: D before C in every period gives DA = L exactly, no JLD set can
   guarantee it).  This is a property of the problem statement (guarantee vs. one schedule), not of the search.
3. Under network load the ranking reverses: at 32 % link load ours solves 50 % vs 30–40 % for McLean and 10 %
   for Verucchi, because the Check and the CP-SAT model reason about the FIFO queues while the baselines' list
   schedulers only avoid link overlap.
4. Scalability is the method's weak point: the exhaustive enumeration of minimal DA-guaranteed sets with the
   Check after every JLD is exponential in the number of chains and the Rule-1 tables grow with the frames per
   link; at 24+ tasks (8–10 chains, 76–101 frames per hyperperiod) it rarely finishes in 60 s.  The time
   budget is the binding constraint; the user said longer runs are acceptable, so a 600 s re-run of the size
   sweep is the obvious next experiment (`--budget 600 --exp size`).
5. Becker's and Verucchi's results reflect the published algorithms under the user's "every hop is a computing
   job" rule; both are dominated on every axis.

## 5a. Corrections made to our own pipeline while building this (all applied, all re-validated)

* `Generator._search` case (i) tested the requirement with the FRESHEST upstream reads (`reach`) instead of the
  paper's "every entry not yet chosen at the smallest value" → the construction missed minimal sets and success
  was non-monotone in α (seed 5001: failed at 1.2, succeeded at 1.0).  Fixed (`Generator.guaranteed`); the
  inherited entry is now a case-(iii) candidate.  The paper's text was right, the code was not.
* The FIFO arrival-order constraint (CP model and `tsn_merge.order_arcs`) was non-strict: two frames entering a
  queue in the same microsecond were assumed to keep the planned order; the hardware does not promise that, and
  the referee's adversarial tie-breaking exposed it (queue backlog).  Now strict (+1 µs).
* The method's budget now also bounds the generation (before, a search without a complete set ran unbounded).
* The Check costs 4–5 s per node on 12-task instances with ~95 frames per hyperperiod (Rule-1 tables up to
  1.3 × 10^5 states on backbone links), i.e. more than a CP-SAT solve of the whole instance (1–2 s).

## 5b. Diagnostic variants (in the jsonl files, not in the figures)

* `ours_table` (table propagation as the only pruning) gives the SAME success and time as the full Check at
  every point of every experiment; `ours_nocheck` (no pruning, CP-SAT on every completed set) is clearly worse
  (α = 1.0: 65 % vs 95 %).  At 24–32 tasks neither helps: the enumeration of minimal sets itself explodes.
* `mclean_iso` (McLean + Craciunas'16 frame isolation in the LS) equals McLean at light load and recovers part of
  the FIFO losses under load (× 4: 100 vs 85 %, × 16: 85 vs 75 %, × 32: 40 vs 30 %); at 24–32 tasks 100 / 95 %.

## 6. How to run

    python validate_fifo.py                 # referee + all methods on the counterexample
    python calib.py 12 0.06 1.5,1.0,0.8 4 20
    python run_sim.py --exp all --reps 20 --budget 60 --workers 4 --cp-workers 4 [--resume]
    python plot_sim.py

## 7. Sim v2 (10-26, loop "完善 simulation") -- why v1 is not enough and what changes

Diagnosis of v1 (sections 1-5): (a) the recorded runs are light -- max link load 1-2 %, max core load 12-22 %, every
message one small frame -- so the TSN queues hardly matter and the problem degenerates to compute scheduling, where a
method that searches one timetable (McLean) is strong; (b) in a purely time-triggered run with exact WCETs a method
that searches ONE schedule can never be weaker than a JLD method on "find a schedule meeting L" (a JLD set must meet L
for EVERY schedule realizing it), so the comparison cannot show what the guarantee is worth; (c) L = alpha * sum of
distinct periods has an instance-dependent meaning; (d) our method does not scale past ~16 tasks in 60 s; (e) the
README's McLean numbers (100 % at alpha 2) and sim_alpha_table.md (50 %, after the strict McLean re-run) disagree.
NOTE: run_sim.DEFAULTS already contain core_util (0.5, 0.7) / link_util (0.25, 0.35) and a load sweep 0.05-0.6, but
no recorded run used them (the jsonl files are all light).

v2 changes:
* **Bound** `common.with_beta`: L = beta * chain_lb, chain_lb = WCETs + store-and-forward transmission of every frame
  over every hop + (T_prod - T_cons) at every edge where a faster task reads a slower one (the re-read delay).  beta = 1
  is the physical floor (period-boundary waiting ignored), so beta has the same meaning on every instance.
* **Instances**: realistic loads via the existing core_util / link_util knobs (calib_v2.py).
* **Dynamic runtime** `runtime_sim.run_dynamic`: the synthesized solution is executed WITHOUT a timetable --
  work-conserving non-preemptive EDF per core, execution times U(bcet, 1) x WCET, strict-priority ungated ports; a JLD
  set can be enforced as precedence.  This tests the paper's claim that the guarantee does not depend on the schedule
  (Lemma 1).  `runtime_sim.run` = the planned timetable with deviations (overruns, jitter, frame delays) and the GCL
  derived from the plan; with zero deviation it agrees with the referee (test_runtime.py: 4/4 instances, same worst
  DA/L).  Its zero-margin GCL makes every late frame wait a hyperperiod, so it measures window margins rather than JLDs
  -- not used for the comparison.
* First dynamic result (test_dynamic.py, v1 instances 5000-5003, alpha 1.2, E = U(0.5, 1) x WCET, 3 draws each):
  our JLD sets enforced -> 0 violating sink jobs and 0 deadline misses in all 12 runs (Lemma 1 holds empirically);
  the same task set without JLDs (what any timetable-only method hands over) -> 5/45, 6/100, 20/40, 70/160 sink jobs
  over L.
* **Calibration (calib_v2.py, 6 heavy instances: core 30-60 %, link 20-40 %):** solved at beta 3 / 2 / 1.5: ours (table)
  4 / 2 / 1, Becker 2 / 0 / 0, Verucchi 1 / 1 / 0, McLean 0 / 0 / 0.  McLean finds no complete schedule even at beta
  100 (387 k SA iterations, best cost ~50 k = W1 + W2 + small rho_D: the list scheduler never places everything), where
  ours / direct need 0.2-1 s -> the heavy profile measures McLean's representation (one period-relative offset per task,
  strict receiver rule, non-preemptive EDF) more than chains.  v2 therefore sweeps a MODERATE profile (core 20-40 %,
  link 10-30 %) in beta and varies the loads separately (cload, load2).
* **direct** (method_direct.py, CP-SAT timetable without JLDs, span objective, consistent reads) is NOT an optimum: it
  constrains L only for chains whose tasks all have the hyperperiod as period (smoke test: fails 5001 / 5003 at alpha
  1.2 that ours solves).  It is reported as a second timetable baseline, not as an upper bound.
* **McLean, strict reading** (the comparison's McLean): 0 of ~70 runs in the first 2/3 of the beta sweep (never a
  complete schedule).  **mclean_lenient** (the generous reading of the earlier runs: data age, a receiver that is too
  early reads the previous frame) solves some (spot check, 4 instances: 2 at beta 3, 1 at beta 1.5) -> added to v2 as
  `mclean_lenient` so the baseline is not judged only by its strictest reading.
