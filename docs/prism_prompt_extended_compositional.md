# Prompt for Prism — write the "Extended Compositional Property" sections of the paper

## 0. Your task

You are extending the paper **"Network-Aware Job-Chain Synthesis for Distributed
Real-Time Systems" (Kefan Wu)**. The paper already contains Section 1 (Application
Model): multi-rate task DAG, cause-effect chains, job chains (immediate backward
chains), data age, and the JLD definitions (edge JLD, edge JLD set, graph JLD,
graph JLD set). The attached PDF is the current state — reuse its notation
EXACTLY; never redefine or contradict anything in it.

Write the next section(s), in LaTeX, containing:

1. the **extended compositional property** of data age (an exact per-edge
   decomposition identity + a two-sided bound with junction correction terms),
   with complete formal proofs;
2. the **schedule-independent per-edge-JLD data-age bounds** (a triple of
   quantities per edge JLD), with complete proofs and a fully worked numeric
   example;
3. the **pruning framework** that uses 1.+2.: edge-level pruning, the two
   graph-level tests (latency-safe certificate / impossibility), the resulting
   three-way partition of the graph JLD set, and soundness theorems with proofs.

Everything you need — statements, proof skeletons, numeric anchors, figure
specs, and a list of known pitfalls — is below. Your job is to turn it into
polished paper prose and complete proofs. Do not invent alternative
formulations; where this prompt marks a decision as "Author's choice", keep the
stated choice and optionally add a footnote.

---

## 1. Existing notation you must reuse (recap of Section 1)

- Task τ_i = (C_i, T_i, D_i): WCET C_i, period T_i, relative deadline D_i.
  Task DAG G_A = (T, E_A), edges e_{i,j} = (τ_i, τ_j).
- Cause-effect chain C = ⟨τ_{i_1}, …, τ_{i_n}⟩; its edges are
  e_q ≜ (τ_{i_q}, τ_{i_{q+1}}), q = 1..n−1. Source τ_{i_1}, sink τ_{i_n}.
- k-th job of τ_i: τ_i^k, release r_i^k, absolute deadline d_i^k, start s_i^k,
  finish f_i^k. Jobs are 1-based.
- Hyperperiod H; J_j(H) = jobs of τ_j released in [0, H); m_j ≜ H / T_j.
- Immediate backward chain of sink job τ_{i_n}^m:
  ←ibc_m(C) = ⟨τ_{i_1}^{k_1}, …, τ_{i_{n-1}}^{k_{n-1}}, τ_{i_n}^m⟩.
- Data age (already defined in the paper — the "next sink" convention):
  DA(←ibc_m(C), S) = f_{i_n}^{m+1} − s_{i_1}^{k_1}.
  D_max(C, S) = max_m DA(←ibc_m(C), S).
- Edge JLD: JLD_{e_{i,j}} = { τ_j^ℓ ← τ_i^{k} }_{τ_j^ℓ ∈ J_j(H)} — one producer
  job per consumer job. Edge JLD set 𝕁𝕃𝔻_{e_{i,j}}; graph JLD
  JLD_{G_A} = (JLD_{e_1}, …, JLD_{e_m}); graph JLD set 𝕁𝕃𝔻_{G_A} = ∏_e 𝕁𝕃𝔻_e.

New notation you should introduce (keep these symbols):

- For an edge e = (τ_i, τ_j) and an edge JLD, write σ: {1..m_j} → {1..m_i} for
  the assignment map, τ_j^ℓ ← τ_i^{σ(ℓ)}. Order-preserving: σ non-decreasing.
- L_C = the data-age bound of chain C; the requirement is D_max(C, S) < L_C
  (STRICT inequality — Author's choice, keep it).
- Junction tasks of C: the interior tasks τ_{i_2}, …, τ_{i_{n-1}}.

---

## 2. Assumptions the section must state up front (label them A1…A6)

State these as a numbered assumption block before the property. All proofs rely
on them; reference them by label inside proofs.

- **A1 (synchronous periodic releases).** r_i^k = (k−1)·T_i, d_i^k = r_i^k + D_i.
  Formulas may also be written abstractly in r/d; the worked examples use A1
  with implicit deadlines D_i = T_i.
- **A2 (job execution).** Every job executes for C_i time units in [s, f];
  f_i^k ≥ s_i^k + C_i. (Preemption is allowed; only this inequality is used.)
- **A3 (per-task sequential order).** Jobs of the same task run in index order:
  f_i^k ≤ s_i^{k+1}.
- **A4 (deadline compliance).** In every schedule considered by the analysis,
  all jobs meet their deadlines: f_i^k ≤ d_i^k. (Schedules that miss a deadline
  are not valid realizations; the certificate below is CONDITIONAL on
  schedulability by design.)
- **A5 (periodic schedule / periodic extension).** The schedule is periodic
  with period H: the job released at r + H starts and finishes exactly H later
  than the job released at r. Job indices beyond the horizon denote these
  periodic copies (e.g. τ_j^{m_j+1} is τ_j^1 shifted by H). NOTE: A5 is
  load-bearing for the wrap-around lower bound (Lemma 5, the "H + C_i + C_j"
  coupled case) — do not weaken it.
- **A6 (JLD-consistent realization).** Given a graph JLD, a schedule S is a
  *realization* of it iff (i) A1–A5 hold and (ii) for every assigned dependency
  τ_j^ℓ ← τ_i^{σ(ℓ)}: s_j^ℓ ≥ f_i^{σ(ℓ)} — the consumer starts only after its
  assigned producer finished, and the runtime delivers to τ_j^ℓ the output of
  exactly τ_i^{σ(ℓ)} (per-dependency buffering). Add a remark: under A6 the
  data actually consumed is fixed by the JLD, so the job chains of C under a
  realization are the **JLD-induced backward chains** (next definition), which
  replace the schedule-derived ←ibc of Section 1.3. Section 1.3's
  latest-writer rule is recovered as the special case where the JLD picks, for
  each consumer, the latest producer finishing before its start.

---

## 3. New definitions to write (label D1…D4)

- **D1 (JLD-induced backward chain).** For a chain C, a graph JLD restricted to
  C gives per-edge maps σ_q for e_q, q = 1..n−1. For each sink job τ_{i_n}^m,
  the JLD-induced backward chain is
  ←ibc_m^{JLD}(C) = ⟨τ_{i_1}^{k_1}, …, τ_{i_n}^{k_n}⟩ with k_n = m and
  k_q = σ_q(k_{q+1}) for q = n−1, …, 1. Its data age under a realization S is
  DA(←ibc_m^{JLD}(C), S) = f_{i_n}^{m+1} − s_{i_1}^{k_1}, and
  D_max(C, S) = max_{m = 1..m_{i_n}} DA(←ibc_m^{JLD}(C), S).
- **D2 (edge segment and segment data age).** For edge e_q and a consumer job
  τ_{i_{q+1}}^ℓ, the *segment chain* is the 2-task chain
  ⟨τ_{i_q}^{σ_q(ℓ)}, τ_{i_{q+1}}^ℓ⟩ with segment data age
  DA_q(ℓ, S) = f_{i_{q+1}}^{ℓ+1} − s_{i_q}^{σ_q(ℓ)}
  (same next-sink convention as the full chain; ℓ+1 wraps periodically via A5).
  Per-edge extremes over one hyperperiod:
  DAmax_q(S) = max_{ℓ=1..m_{i_{q+1}}} DA_q(ℓ, S),
  DAmin_q(S) = min_{ℓ=1..m_{i_{q+1}}} DA_q(ℓ, S).
  Remark to include: the segments of consecutive edges OVERLAP on the junction
  task — this overlap is exactly what the identity below accounts for; it is
  the reason the property is called "extended" (it yields both directions,
  unlike additive upper-bound-only composition; cite Günzel et al., RTAS 2021
  for the classical one-sided additive composition and position ours against it
  in one short paragraph).
- **D3 (junction overlap).** For a full chain ←ibc_m^{JLD}(C) visiting job
  τ_{i_{q}}^{k_q} of interior task τ_{i_q} (q = 2..n−1), the junction overlap is
  O_q(m, S) = f_{i_q}^{k_q + 1} − s_{i_q}^{k_q}.
- **D4 (timing-feasible, order-preserving edge JLD sets).** Producer τ_i^k is
  *usable* by consumer τ_j^ℓ iff r_i^k + C_i ≤ d_j^ℓ − C_j (it can finish
  before the consumer's latest start under A4). 𝕁𝕃𝔻_e is restricted to
  assignments that are (i) order-preserving and (ii) pointwise usable, with
  σ(ℓ) ∈ {1..m_i} (producers of the same hyperperiod). One-sentence remarks:
  order preservation loses no data-age-optimal choices; usability is necessary
  for A6+A4 to be satisfiable pointwise.

---

## 4. Lemma 1 (decomposition identity) and Lemma 2 (overlap sandwich)

**Lemma 1 (exact decomposition).** For every realization S and every sink job m:
DA(←ibc_m^{JLD}(C), S) = Σ_{q=1}^{n−1} DA_q(k_{q+1}, S) − Σ_{q=2}^{n−1} O_q(m, S),
where (k_1,…,k_n) are the jobs of ←ibc_m^{JLD}(C).

*Proof to write (telescoping, 4 lines):*
Σ_q DA_q(k_{q+1}) = Σ_q [ f_{i_{q+1}}^{k_{q+1}+1} − s_{i_q}^{k_q} ]
= ( f_{i_n}^{m+1} − s_{i_1}^{k_1} ) + Σ_{q=2}^{n−1} ( f_{i_q}^{k_q+1} − s_{i_q}^{k_q} ).
The first bracket is the full-chain DA; each remaining summand is O_q. ∎
Emphasize: the identity is EXACT — no slack is introduced by the decomposition
itself; all conservatism enters only through the bounds on O_q and on DA_q.

**Lemma 2 (overlap sandwich).** For every realization and every junction q:
2·C_{i_q} ≤ O_q ≤ T_{i_q} + D_{i_q} (= 2·T_{i_q} under implicit deadlines).

*Proof to write:* Lower: f^{k+1} ≥ s^{k+1} + C (A2) ≥ f^k + C (A3) ≥ s^k + 2C
(A2). Upper: f^{k+1} ≤ d^{k+1} = r^{k+1} + D = r^k + T + D (A1, A4) and
s^k ≥ r^k. ∎

---

## 5. Theorem 1 (extended compositional property, two-sided)

**Theorem 1.** For every realization S of a graph JLD and every chain C:

(UB)  D_max(C, S) ≤ Σ_{q=1}^{n−1} DAmax_q(S) − 2 Σ_{q=2}^{n−1} C_{i_q}.

(LB)  For every pivot edge e_p and every segment chain of e_p that is
*realized* in some ←ibc_m^{JLD}(C) (i.e., its consumer job lies in the image of
the downstream assignment composition σ_{p+1} ∘ … ∘ σ_{n−1} applied to sink
jobs — for p = n−1 this is every sink job):
D_max(C, S) ≥ DA_p(ℓ, S) + Σ_{q≠p} DAmin_q(S) − Σ_{q=2}^{n−1} (T_{i_q} + D_{i_q}).

*Proof to write.* (UB): take the maximizing ibc; apply Lemma 1; drop each O_q
to its Lemma-2 lower bound 2C; bound each of its segments by DAmax_q. (LB):
take the full ibc that realizes the pivot segment (exists by the realization
premise); apply Lemma 1; every other segment of that ibc is ≥ DAmin_q (min over
ALL consumers, hence over the realized ones); bound each O_q by its Lemma-2
upper bound; D_max dominates this chain's DA. ∎

**Required remarks after Theorem 1 (write all three):**
1. *Realization condition.* For the last edge (p = n−1) the condition is vacuous
   — every sink job anchors a chain — so the last-edge pivot is unconditionally
   sound. For interior pivots, the set of realized consumer jobs is computable
   from the graph JLD (image of the downstream σ composition); a consumer job
   skipped by downstream assignments does not appear in any full chain, and its
   segment may not lower-bound D_max. This is why the impossibility test below
   is stated with realized pivots.
2. *Two-sidedness.* The classical compositional result gives only (UB)-style
   additive upper bounds; the exact identity + the two-sided sandwich of the
   junction overlap is what also yields (LB). The junction correction −2ΣC in
   (UB) additionally TIGHTENS the classical sum.
3. *Where slack lives.* (UB) is loose only by the O_q gap (O_q − 2C) and by
   max-decoupling across edges; (LB) by the O_q gap (T+D − O_q) and
   min-decoupling. Optional forward reference: per-JLD junction bounds and
   coarser (multi-edge) segments tighten both; treat as future/refinement
   sections, one sentence only.

---

## 6. Schedule-independent per-edge-JLD bounds (the triple)

These make Theorem 1 usable BEFORE any schedule exists: each DA_q / DAmax_q /
DAmin_q is replaced by a bound valid for EVERY realization, computable from the
edge JLD alone (releases, deadlines, WCETs).

**D5 (latest producer start).** For edge e = (τ_i, τ_j) with assignment σ, let
F(k) = min{ ℓ : σ(ℓ) = k } (earliest reader of producer τ_i^k; defined for
producers that are read). Then define
LS(k) ≜ min( d_i^k, d_j^{F(k)} − C_j ) − C_i.

**Lemma 3 (LS is valid).** In every realization, s_i^k ≤ LS(k).
*Proof:* f_i^k ≤ d_i^k (A4); the earliest reader starts by d_j^{F(k)} − C_j
(A2+A4) and after f_i^k (A6), so f_i^k ≤ d_j^{F(k)} − C_j; subtract C_i (A2). ∎
*Required remark (shared-producer consistency):* a producer read by several
consumers has ONE start time; its EARLIEST reader gives the binding constraint,
and this single LS(k) must be used in every chain sourced at τ_i^k. (Using each
chain's own reader here would be unsound — this is a known pitfall, see §10.)

**D6 (per-consumer bounds).** For each consumer job ℓ of the edge (source
k = σ(ℓ); next sink ℓ+1 with the A5 wrap):

- Upper: **DA_UB(ℓ) = d_j^{ℓ+1} − r_i^{σ(ℓ)}**, where d_j^{m_j+1} ≜ d_j^1 + H.
- Lower: with i* ≜ σ(ℓ+1) for ℓ < m_j and i* ≜ σ(1) for ℓ = m_j (wrapped):
  - if ℓ < m_j:
    DA_LB(ℓ) = max{ r_j^{ℓ+1} + C_j − LS(σ(ℓ)),
                    [i* ≠ σ(ℓ)] · ( r_i^{i*} + C_i + C_j − LS(σ(ℓ)) ),
                    C_i + 2C_j }.
  - if ℓ = m_j (wrap):
    DA_LB(m_j) = max{ H + r_j^1 + C_j − LS(σ(m_j)),
                      [i* ≠ σ(m_j)] · ( H + r_i^{i*} + C_i + C_j − LS(σ(m_j)) ),
                      [i* = σ(m_j)] · ( H + C_i + C_j ),
                      C_i + 2C_j }.
    ([P] · x means the term is present only when P holds.)

**Lemma 4 (DA_UB valid).** In every realization, DA_q(ℓ, S) ≤ DA_UB(ℓ).
*Proof:* f_j^{ℓ+1} ≤ d_j^{ℓ+1} (A4, and A5 for the wrap); s_i^{σ(ℓ)} ≥ r_i^{σ(ℓ)}. ∎

**Lemma 5 (DA_LB valid).** In every realization, DA_q(ℓ, S) ≥ DA_LB(ℓ).
*Proof to write, term by term (this is the delicate lemma — keep all cases):*
- Release term: f_j^{ℓ+1} ≥ r_j^{ℓ+1} + C_j (A1, A2); s ≤ LS (Lemma 3).
- Own-producer term (i* ≠ σ(ℓ)): the next sink waits for ITS OWN assigned
  producer (A6): f_j^{ℓ+1} ≥ f_i^{i*} + C_j ≥ r_i^{i*} + C_i + C_j.
- Physical floor: f_j^{ℓ+1} ≥ f_j^ℓ + C_j (A3+A2) ≥ s_j^ℓ + 2C_j ≥
  f_i^{σ(ℓ)} + 2C_j (A6) ≥ s_i^{σ(ℓ)} + C_i + 2C_j (A2) — so DA ≥ C_i + 2C_j
  independently of LS.
- Wrap, uncoupled (i* ≠ σ(m_j)): next sink is τ_j^1 shifted by H (A5); its own
  producer is τ_i^{i*} shifted by H: f ≥ H + r_i^{i*} + C_i + C_j.
- Wrap, coupled (i* = σ(m_j)): the next-hyperperiod copy of the SOURCE feeds
  the next sink; by A5 its start is s_i^{σ(m_j)} + H, so
  f_j^{1}+H-copy ≥ (s + H) + C_i + C_j, giving DA ≥ H + C_i + C_j — pushing the
  source later pushes the next sink later too, so the H-term survives ANY
  placement. (This is the case that makes A5 load-bearing.) ∎

**D7 (the per-JLD triple).** For an edge JLD p on edge e:
DA_max^UB(p) = max_ℓ DA_UB(ℓ);  DA_max^LB(p) = max_ℓ DA_LB(ℓ);
DA_min^LB(p) = min_ℓ DA_LB(ℓ).
State the chain of validity: for every realization S,
DA_max^LB(p) ≤ DAmax_e(S) ≤ DA_max^UB(p) and DA_min^LB(p) ≤ DAmin_e(S).
Also state: all three are computable in O(m_j) per edge JLD, and they depend
ONLY on that edge's JLD — the independence that makes composition across edges
possible.

**REQUIRED worked example (verbatim numbers; also serves as your self-check).**
Edge with T_i = T_j = 20, C_i = C_j = 1, implicit deadlines, H = 40; producers
τ_i^1, τ_i^2, consumers τ_j^1, τ_j^2.
- Pattern σ = (1,1) (both consumers read τ_i^1):
  LS(1) = min(20, 20−1) − 1 = 18.
  DA_UB: ℓ=1: d_j^2 − r_i^1 = 40 − 0 = 40; ℓ=2 (wrap): d_j^1 + H − 0 = 60.
  DA_LB: ℓ=1: max(20+1−18, C_i+2C_j) = max(3, 3) = 3 (coupled i*=σ(1), no
  own-producer term);
  ℓ=2 (wrap, coupled σ(1)=σ(2)=1): max(40+0+1−18, 40+1+1, 3) = max(23, 42, 3) = 42.
  Triple: (DA_max^UB, DA_max^LB, DA_min^LB) = **(60, 42, 3)**.
- Pattern σ = (1,2): LS(1) = 18, LS(2) = min(40, 39) − 1 = 38.
  DA_UB: ℓ=1: 40 − 0 = 40; ℓ=2: 60 − 20 = 40.
  DA_LB: ℓ=1 (i* = 2 ≠ 1): max(20+1−18, 20+1+1−18, 3) = max(3, 4, 3) = 4;
  ℓ=2 (wrap, i* = σ(1) = 1 ≠ 2): max(40+0+1−38, 40+0+1+1−38, 3) = max(3, 4, 3) = 4.
  Triple: **(40, 4, 4)**.
Present pattern (1,1) in a short timeline figure (see §9) and spell out the 42:
the next-hyperperiod τ_j^1 must wait for the next-hyperperiod τ_i^1, which by
periodicity starts exactly H after the source — so delaying the source cannot
shrink this age below H + C_i + C_j.
**Self-check: if your formulas do not reproduce (60, 42, 3) and (40, 4, 4),
you have transcribed something wrong — stop and fix before continuing.**

---

## 7. The pruning framework (how the property is used)

Structure this subsection as: pipeline overview → Step A (edge pruning) →
graph-level tests → partition + soundness theorems → what remains undecided.

**Pipeline overview (one paragraph + optional small flow figure).**
(1) Build each edge JLD set per D4. (2) Edge-level pruning (Step A) shrinks the
sets. (3) Graph JLDs = one edge JLD per edge; each is classified by two
schedule-independent tests into: provably latency-violating (pruned),
latency-safe (certified), or latency-undetermined. (4) Only the undetermined
ones need a schedule + exact data-age check; the safe ones need only a
schedulability check. Use EXACTLY this terminology (Author's final choice):

- **latency-possible** = not provably violating (the complement of pruned;
  it CONTAINS latency-safe). Include the caveat verbatim in a remark:
  latency-possible is a claim about latency bounds only — NOT "feasible in
  reality": it may contain graph JLDs whose every deadline-meeting schedule
  violates some bound (lower bound too loose to prove it) and graph JLDs with
  no deadline-meeting realization at all.
- **latency-safe** = "schedulable ⇒ latency OK": every deadline-meeting
  realization meets every chain bound. It does NOT assert that a realization
  exists.

**Plug Theorem 1 + D7 together (state as a corollary).** For every realization
S of a graph JLD (p_{e_1}, …), every chain C:
D_max(C, S) ≤ U(C) ≜ Σ_q DA_max^UB(p_{e_q}) − 2 Σ_junc C_{i_q}, and for the
last-edge pivot, D_max(C, S) ≥ B(C) ≜ DA_max^LB(p_{e_{n−1}}) +
Σ_{q≠n−1} DA_min^LB(p_{e_q}) − Σ_junc (T_{i_q} + D_{i_q}); more generally
B_p(C) for any pivot p whose witness consumer is realized (per the Theorem 1
condition), and B*(C) = max over admissible pivots.

**Theorem 2 (latency-safe certificate).** If U(C) < L_C for every chain C, the
graph JLD is latency-safe. *Proof:* immediate from the corollary. ∎

**Theorem 3 (impossibility).** If B*(C) ≥ L_C for some chain C, then NO
realization of the graph JLD satisfies D_max(C, S) < L_C — the graph JLD is
provably violating and is pruned. *Proof:* immediate. ∎
*Required remark:* with only the last-edge pivot the test is unconditional;
enlarging the pivot set requires the realization condition, which is
computable per graph JLD from the σ images. (Do NOT claim the all-pivots
variant is unconditionally sound.)

**Step A (edge-level pruning), state as Theorem 4.** For edge e, chain C ∋ e,
and p ∈ 𝕁𝕃𝔻_e: if
DA_max^LB(p) + Σ_{e′∈C, e′≠e} min_{p′∈𝕁𝕃𝔻_{e′}} DA_min^LB(p′)
− Σ_junc (T + D) ≥ L_C
(with e as an admissible pivot for C — unconditional when e is C's last edge),
then p appears in NO latency-possible graph JLD and can be deleted from
𝕁𝕃𝔻_e. Deletions can only increase other edges' set-minima, so iterating to a
fixpoint remains sound (state this monotonicity in one sentence). Every graph
JLD pruned transitively by Step A would also fail Theorem 3 — Step A is a
set-level accelerator, not a new condition.

**Partition summary (small displayed equation).**
𝕁𝕃𝔻_{G_A} = Pruned ⊎ Undetermined ⊎ Safe, with
latency-possible = Undetermined ⊎ Safe. Then one short paragraph: Safe ⊆
possible holds structurally (a graph JLD passing Theorem 2 can never trigger
Theorem 3 — you may include the one-line argument: U(C) < L_C forces
B*(C) ≤ U(C) < L_C since every DA_LB ≤ DA_UB pointwise and the junction
corrections only widen the gap); downstream work per class as in the pipeline
overview.

**Closing remarks of the section (keep brief, one sentence each):**
- Conservatism is one-sided by class: Theorem 2 can fail to certify a truly
  safe graph JLD; Theorem 3 can fail to prune a truly violating one; neither
  can mislabel (relative to its stated pivot set).
- The per-edge decomposition maximizes the number of junction terms; the
  Σ(T+D) slack in (LB) therefore grows with chain length. Tightenings — 
  per-JLD junction-overlap bounds replacing the constants, and coarser
  multi-edge segments analyzed jointly — are developed in [forward reference /
  future section]; do not elaborate here.
- If reaction-time bounds are also required, cite the maximum reaction time =
  maximum data age equivalence (Günzel et al., ECRTS 2023) in one sentence so
  all results transfer.

---

## 8. Optional (include only if it flows naturally, ≤ half a page total)

- A remark that all tests are O(#edges) per graph JLD and that the number of
  candidates passing each test can be counted by convolving per-edge
  histograms of the triple, without enumerating 𝕁𝕃𝔻_{G_A} — cite as
  implementation/evaluation forward reference.
- A remark on network extension: for a remote edge, the dependency expands
  through per-hop network jobs; the property is unchanged because all bounds
  use only releases/deadlines/starts/finishes of jobs. One sentence, forward
  reference only.

---

## 9. Figures to produce (TikZ, style-matched to the paper's Fig. 2)

- **Fig. A (identity).** A 3-task chain ⟨τ_A, τ_C, τ_D⟩ timeline (reuse the
  paper's Fig. 2 layout): draw the full-chain DA interval, the two segment DA
  intervals, and the junction overlap interval on τ_C, visually showing
  DA = DA_1 + DA_2 − O. Label O with its sandwich [2C_C, T_C + D_C].
- **Fig. B (worked example).** The 20/20/H=40 edge, pattern (1,1): two
  producer jobs, two consumer jobs, plus the next-hyperperiod copies (dashed);
  mark LS(1) = 18, the wrap chain from s_i^1 to the next-hyperperiod f_j^1,
  and the resulting age 42. A second row (or sub-figure) for pattern (1,2)
  with age 4 makes the contrast crisp.

---

## 10. Pitfalls — things you MUST NOT get wrong

1. Data age is f(NEXT sink) − s(source) — never the reduced f(sink) − s(source).
   All formulas above already use the next-sink convention; keep it everywhere.
2. LS(k) is bound by the EARLIEST reader of the producer in this edge JLD (a
   shared producer has one start). Never use each chain's own reader.
3. The next sink waits for its OWN assigned producer (the [i* ≠ σ(ℓ)] term) —
   omitting it, or applying it when i* = σ(ℓ) (coupled), is wrong.
4. The wrap chain exists for the LAST consumer of every edge and uses A5; the
   coupled wrap case gives H + C_i + C_j REGARDLESS of LS. This is the "42" in
   the worked example — reproduce it exactly.
5. Junction corrections: UB subtracts 2·C per junction; LB subtracts (T + D)
   per junction (2T implicit). Do not mix them up; do not apply them to the
   source or sink tasks — junctions are INTERIOR tasks only.
6. Strict inequalities: the requirement is D_max < L_C; certificate uses
   U(C) < L_C; impossibility uses B*(C) ≥ L_C.
7. The impossibility side needs the realized-pivot condition; the last edge is
   always admissible. Do not present the all-pivots test as unconditionally
   sound.
8. Latency-safe does not assert schedulability (the implication is vacuous if
   no realization exists); latency-possible does not assert real feasibility.
   Keep both caveats.
9. The identity (Lemma 1) is exact — do not call it a bound; conservatism
   enters only via Lemma 2 and D6/D7.
10. Keep the paper's 1-based job indices and symbols (r, d, s, f, H, C_i, T_i,
    D_i, σ, 𝕁𝕃𝔻). No 0-based indexing anywhere.

## 11. Deliverable format

- LaTeX source for the new section(s), numbered to follow the existing
  Section 1 (adjust labels/refs as needed), compiling with a standard
  article + amsmath/amsthm setup; include the \newtheorem lines you need in a
  comment at the top.
- Full proofs (not sketches) for Lemmas 1–5 and Theorems 1–4; the proofs are
  short — completeness over length.
- The two worked-example computations written out digit by digit, ending on
  (60, 42, 3) and (40, 4, 4).
- TikZ code for Fig. A and Fig. B in the style of the paper's existing figures.
- English, formal register matching the existing text; define every symbol
  before first use; no marketing language.
