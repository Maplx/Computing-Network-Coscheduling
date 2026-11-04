# Slide text — Certified JLDs for multi-rate DAGs: from an astronomical candidate space to a small antichain

Top-down order: problem → answer in one slide → why certified → model → certificate → order → theorem → construction → example → DAG → validation → scale → pipeline after the antichain → prior work → limits.
Figures: `figures/fig_antichain_timeline.png`, `figures/fig_antichain_hasse.png`, `figures/fig_antichain_dag.png`
(Hasse figure to be regenerated with the strict tie rule: 12 nodes instead of 14.)

---

## 1 — Title
Certified Job-Level Dependencies for Multi-Rate DAGs:
from an astronomical candidate space to a small antichain

## 2 — The problem, top level
- Input: task DAG with periods/WCETs, data edges, chains with latency bounds; task-to-CU placement; fixed TSN GCL.
- Output: job-level dependencies (which producer job each consumer job reads) + a time-triggered schedule (compute + frames) meeting deadlines, GCL slots and every chain's latency bound.
- Cost model: time = (#candidate JLDs) × (analysis per candidate).
- Candidate JLDs per chain: 10^9 – 10^13 for N = 5..8 at hp ≤ 300; the compositional pruning keeps 5–40% at α = 1.
- This talk: how to cut the first factor without enumerating candidates.

## 3 — The answer in one slide
- Split JLDs into four classes: certified (latency holds for every deadline-feasible schedule) / possible (holds for some schedule) / impossible / dead.
- The certified class has structure: it is upward closed in a "freshness" order; schedulability is downward closed.
- Theorem: a certified & schedulable JLD exists ⇔ one of the minimal certified JLDs (an antichain) is schedulable.
- The antichain is constructed directly (no enumeration), output-polynomial; validated against brute force on 268 instances.
- NP-hard schedulability checks: from #candidates to #antichain. Scale: 10^11 candidates → ~10^3 minimal elements in seconds.

## 4 — Why "certified" is the right first target
- A certified JLD guarantees latency by precedence alone: the scheduler only needs deadlines, and any later re-scheduling stays correct.
- This is exactly the object Becker et al. (RTCSA'16) synthesize heuristically: "meet all age constraints with the fewest added dependencies, independent of the scheduler".
- We characterize this class exactly, construct all its minimal members, and connect it to schedulability under CU contention and a fixed GCL.
- If the class is empty or unschedulable, we fall back to schedule-enforced latency (slide 14).

## 5 — Model decisions (fixed for this work)
- Floor semantics: "consumer reads P_j" = consumer starts after P_j finishes; a fresher value may be read (age only shrinks). No "not-yet-overwritten" constraint.
- Local edge = shared register; overwritten when the next producer finishes; on a tie the new value is kept.
- Remote edge: frames through a fixed GCL; a consumer may be served by any frame at least as fresh as its floor; frames chosen by the schedule.
- One hyperperiod from t = 0; chains run from a DAG source task to a DAG sink task; L = Σ distinct periods.
- Windows per consumer: [oldest value still visible, newest producer that can finish in time].

## 6 — The certificate is an index threshold
- Worst-case age of sink job m of chain c = d(m) − r(src), src = the source job reached by following the reads backwards.
- Certified ⇔ for every chain and sink: src index ≥ θ_{c,m} = ⌊(d(m) − L_c)/T_src⌋ + 1.
- Exact under the chain definition (sink has no readers, source has no producers).
- Example (figure): A = 5, B = 10, C = 20, WCET 1, L = 18. C0 needs source ≥ A1. Windows: B0 ∈ A0..A1, B1 ∈ A1..A3, C0 ∈ B0..B1 → 12 JLDs, 9 certified.
[fig_antichain_timeline]

## 7 — Freshness order: two monotonicity lemmas
- g ≤ h iff every read of h is at least as fresh as in g (partial order).
- Lemma A: certified is upward closed — fresher reads only move sources later.
- Lemma B: schedulable is downward closed — staler reads only relax precedence; deadlines, CU non-overlap and GCL slots do not depend on the reads.
- Minimal certified elements = "just fresh enough": any single read made one step staler breaks certification.
[fig_antichain_hasse: 9 green, 2 red-boxed minimal elements (A1,A1,B0), (A0,A1,B1)]

## 8 — The theorem
- Certified ∧ schedulable exists ⇔ some minimal certified element is schedulable.
- Proof: take a certified, schedulable h; descend to a minimal m ≤ h; h's schedule is a schedule of m (Lemma B).
- Consequence: if every minimal element is proved unschedulable, no certified JLD is schedulable — a proof, not a heuristic failure.
- Holds with CU contention and GCL slot contention (frames are the schedule's choice).

## 9 — Constructing the antichain without enumeration
- Every read has one of two roles: pinned (not on any sink's path → oldest legal position) or carrier (inherits a sink's requirement "source ≥ θ" → exactly fresh enough).
- Requirements flow from sinks to sources: the sink's requirement lands on the producer job it reads; at the source edge it becomes a lower bound on the read.
- The only freedom: at each edge, which job carries the requirement. Branch only there, filtered by a necessary tightness test (floor Λ, ceiling H, "the job below cannot suffice").
- Phase 2: exact one-step tightness check on each candidate; survivors = exactly the minimal elements (proved).
- Cost per candidate O(J · w · #chains); output-polynomial overall.

## 10 — The example, end to end
- Step 0: C0 → "source ≥ A1".
- Edge B→C: C0 reads B0 (oldest) → B0 carries; or C0 reads B1 (B0 could stay at A0 < A1) → B1 carries.
- Edge A→B: carrier reads A1; the other B job is pinned.
- Candidates (A1,A1,B0) and (A0,A1,B1); both pass the tightness check.
- 12 JLDs never enumerated; 2 candidates generated; 2 minimal elements.
[mermaid tree from ANTICHAIN.md §5.1]

## 11 — DAGs
- Requirements carry a chain label; a job may carry several; each propagates along its own chain's in-edge; on a shared edge, take the max.
- Tasks processed in reverse topological order (a task's requirements are complete once all its consumers are done).
- Chains sharing no edge are independent: the antichain is the product of per-component antichains — kept factored, never expanded.
- Example: A and B both feed C, C feeds D; chains A→C→D (L = 18), B→C→D (L = 16): 72 JLDs, 45 certified, 2 minimal elements, 2 candidates.
[fig_antichain_dag]

## 12 — Validation
- 268 small instances: single chains N = 3..5 (three period pools, W = 1 and W = T/4) and layered DAGs (six shapes, two pools), both boundary conventions.
- Brute force: enumerate all JLDs (≤ 60k), exact worst-case age (T5, floor semantics), true minimality by pairwise comparison.
- Result: algorithm output = brute-force minimal set in all 268 cases; threshold certificate = exact certificate in all cases.
- Brute force up to 100 s per instance; algorithm ≤ 3 ms.

## 13 — Scale (preliminary; final table after the strict-window rerun)
- Main-experiment chains (NONHARM, N = 5..8, identical draws): raw 10^9 – 10^13.5 → minimal elements 1 … ~3·10^3; ≤ 12 s.
- Layered DAGs with edge-disjoint chains: factored antichain, e.g. 3 components of size 3125 / 100 / 19683 from 23k candidates in 4 s (product 6·10^9 never expanded).
- Honest limits: candidates exceed minimal elements by 10–35× (the tightness estimate is inexact one level up); DAGs with many edge-sharing chains have antichains of 10^4+ and hit the candidate cap. Observed sizes are products of small primes → a second-level factorization (by sink groups) is the next step.

## 14 — After the antichain: deciding schedulability under a fixed GCL
- Layer 0, necessary (poly): contention-free ASAP with best-case GCL arrival; CU load; per-link slot matching. Rejects.
- Layer 1, constructive (poly): list scheduling with the minimal element as precedence, frames greedily into GCL slots. Accepts.
- Layer 2, exact: CP-SAT over starts and frame slots; reads in [minimal element, window top], frames per served producer; the whole antichain as one table constraint per component. Decides "certified ∧ schedulable".
- Layer 3, if empty: latency enforced by the schedule (age constraints in CP-SAT), antichain as hint, per-chain mixing (keep certified chains, relax only the blocking ones).
- Layer 4: infeasibility evidence (CU / link / chain) back to the designer.

## 15 — Relation to prior work
| | Becker RTCSA'16 | This work |
| --- | --- | --- |
| Goal | fewest JLDs meeting age bounds, scheduler-independent | same object: minimal certified elements |
| Space | ≤ 1 dependency per edge, LCM-periodic | per consumer job, whole hyperperiod |
| Method | greedy heuristic, one solution, "unsuccessful" ≠ infeasible | exact construction of all minimal elements, with proof |
| Multiple chains | one at a time, by length | jointly, chain-tagged requirements |
| Schedulability / network | none | theorem + CP on the antichain, fixed GCL |

- Per-candidate analysis (EST/LFT, longest paths) is standard (Verucchi RTAS'20); the contribution is the structure of the candidate set and the search over it.

## 16 — Limitations and next steps
- Output-polynomial, not polynomial: the antichain can be exponential (2^(N−1) for a single sink); no size bound proved yet.
- Counting without listing: open.
- Only the certified class has this structure; the possible class stays with the solver.
- Next: strict-window rerun and final tables; CP-SAT table-constraint implementation (Layer 2); Becker's heuristic vs exact certified frontier on identical chains; CP on the antichain vs CP on the full space.
