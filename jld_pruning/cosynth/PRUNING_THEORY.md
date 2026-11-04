# Candidate reduction for graph JLDs: envelope pruning and the freshness order

Self-contained statement of the pruning / classification theory (09-17). It
replaces the compositional property entirely; nothing below sums per-edge
bounds. Code: `envelope.py` (set-level tests), `dacalc.py` (exact per-candidate
quantities used in proofs and as ground truth), `exp_envelope.py`,
`exp_order.py`, `exp_prune_main.py` (experiments).

## 0. Setting (the user's problem, 09-16)

* Chain `τ_1 → … → τ_N`, periods `T_t`, WCET `C_t`, implicit deadlines, one
  hyperperiod `H` from `t = 0` with **no history** (no reads of the previous
  hyperperiod). Job `J_{t,k}`, release `r = kT_t`, deadline `d = (k+1)T_t`.
* Compute side: start times are free, a job only has to finish by its deadline
  (`r ≤ s`, `s + C ≤ d`, same-task order `s_{t,k+1} ≥ s_{t,k} + C_t`).
* Local edge (same ECU): shared register. Consumer `J_{c,l}` reads the value
  present at its start; producer `J_{p,i}` writes at its finish. Reading `P_i`
  means `s_{p,i} + C_p ≤ s_{c,l} ≤ s_{p,i+1} + C_p` (a tie keeps the old value).
* Remote edge: **JLD-designated flows**. Only a producer job that some
  consumer reads sends one frame, shared by all its readers, through the fixed
  GCL along the manual route; contention-free traversal `Γ_e` (earliest window
  ≥ ready time per hop) is monotone. Reading `P_i` means
  `Γ_e(s_{p,i} + C_p) ≤ s_{c,l}`; there is no overwrite row.
* Edge JLD `σ_e : {0..n_c−1} → {0..n_p−1}` order-preserving with
  `σ_e(l) ∈ [lo_e(l), hi_e(l)]`, the window from `p_oldest` (register floor,
  local edges) and `p_latest` (finish before the consumer's latest start).
  Graph JLD `g = (σ_e)_e`; raw space `∏_e |S_e|`.
* Chain bound `L`; sink-semantics data age of sink job `m`:
  `DA_g(m,S) = s_{N,m} + C_N − s_{1,src_g(m)}`, `src_g(m)` the composed source.
* Per graph JLD (exact, one Bellman–Ford each, `dacalc.py`):
  `real(g)` = a deadline-feasible realization exists;
  `D*(g)` = smallest achievable `max_m DA` (max cycle ratio);
  `D^max(g)` = largest `max_m DA` over deadline-feasible realizations
  (longest path without age rows).

**The four classes** (what the user asked for):

| class | definition | meaning |
| --- | --- | --- |
| CERT ∩ REAL | `real(g)` and `D^max(g) < L` | any schedule that meets deadlines meets `L`; and one exists |
| CERT \ REAL | `D^max(g) < L` on the relaxed graph, no realization | latency-safe but not schedulable (contention-free) |
| POSS \ CERT | `real(g)`, `D*(g) < L ≤ D^max(g)` | some schedules meet `L`, some do not: needs the exact check |
| IMP | `¬real(g)` or `D*(g) ≥ L` | no schedule meets deadlines and `L` |

Under resource contention (shared CU, link) `real` is only a necessary
condition; every statement below is for the contention-free relaxation, which
is the setting of the compositional framework too.

## 1. Envelope pruning (set level, no enumeration)

**Definition (envelope of an edge set).** For edge `e` with window
`[lo_e(l), hi_e(l)]` per consumer `l`, the envelope `Ê_e` is the constraint set
in which every lower-bound row takes its loosest member of `S_e` and every
upper-bound row its loosest member:
precedence `s_{c,l} ≥ a_e(lo_e(l))` (stalest read gives the earliest
availability); register overwrite `s_{c,l} ≤ a_e(hi_e(l)+1)` (freshest read
gives the latest overwrite); and for every sink `m` the age row points to the
**freshest composed source** `src^hi(m)` obtained by composing the `hi` maps.

**Lemma 1 (envelope soundness).** Fix edge `e` and `p ∈ S_e`. Let `G_env(p)` be
the constraint graph with `p`'s own rows on edge `e` and `Ê_{e'}` on every
other edge. For every completion `g ∋ p`: every row of `G(g)` implies the
corresponding row of `G_env(p)`. Hence
(i) `G_env(p)` has no deadline-feasible solution ⇒ `¬real(g)` for all `g ∋ p`
("dead");
(ii) `D*_env(p) ≥ L` ⇒ `D*(g) ≥ L` for all `g ∋ p` ("impossible").

*Proof.* Precedence: `a_e(i)` is non-decreasing in `i` (same-task order and
monotone `Γ_e`), so `a(σ(l)) ≥ a(lo(l))`. Overwrite: `a(σ(l)+1) ≤ a(hi(l)+1)`.
Age: the composed source index of `g` is pointwise `≤` the composed `hi`
index (composition of order-preserving maps bounded above by the `hi` maps),
so `s_{src_g} ≤ s_{src^hi}` by same-task order and the row
`s_{src^hi} ≥ s_{snk} + C − D` is implied by the row for `src_g`. A solution of
`G(g)` therefore solves `G_env(p)` with the same `D`. ∎

**Lemma 2 (membership witness).** If `g^w = p ∪ {hi_{e'}}_{e' ≠ e}` (the
freshest completion) satisfies `D^max(g^w) < L`, then `p` lies in a certified
graph JLD. *(Trivial: `g^w` is one.)* The witness is not necessary; the
freshest completion may be dead while a staler one is certified.

Cost: `Σ_e |S_e|` Bellman–Ford passes — linear in the edge sets, never the
product. On huge sets the envelope itself needs no enumeration: `lo`, `hi` and
`src^hi` come from the windows.

**Measured** (`exp_envelope.py`, 30 chains, 781 ejlds, every graph JLD
enumerated as the oracle): dead: envelope 324 = oracle 324; impossible:
envelope 353 vs oracle 361 (98 %); the compositional Step A (junction-aware,
sink semantics): 36, of which 11 are unsound deletions. Ceiling: in the 19
instances with a realizable graph JLD only 18 % of ejlds are deletable by *any*
set-level method (the rest occur in some possible graph JLD).

## 2. The freshness order and what it does to the four classes

**Definition.** `g ≤ h` iff `σ^g_e(l) ≤ σ^h_e(l)` for all `e, l` ("h reads at
least as fresh everywhere"). `(∏_e S_e, ≤)` is a finite lattice.

**Lemma A (certified is an up-set on realizable graph JLDs).** Designated-flow
/ buffered semantics (no overwrite rows): if `D^max(g) < L`, `g ≤ h` and
`real(h)`, then `D^max(h) < L`.
*Proof.* `D^max(h) = max_m [LF_h(N,m) − ES_h(src_h(m))]`. Upper-bound rows are
the same in `G(g)` and `G(h)` (deadlines only), so `LF_h = LF_g`. Fresher reads
give `src_h(m) ≥ src_g(m)` and more/tighter precedence rows, so
`ES_h(src_h(m)) ≥ ES_g(src_g(m))`. ∎

**Lemma B (realizable is a down-set).** Same semantics: if `real(h)` and
`g ≤ h` then `real(g)`.
*Proof.* Every row of `G(g)` is a precedence row `s_{c,l} ≥ a(σ^g(l))` with
`σ^g(l) ≤ σ^h(l)`, hence implied by the row of `G(h)`; the realization of `h`
realizes `g`. ∎

With the local-register overwrite row both lemmas can fail (the row is an
upper bound that tightens with staler reads). Measured (`exp_order.py`, 30
chains, millions of comparable pairs): A violated in 8 pairs, B in one instance
(408 pairs), all attributable to that row.

**Theorem (minimal certified antichain).** Under Lemmas A and B, a certified
realizable graph JLD exists iff some **minimal element** of the certified up-set
`CERT = {g : D^max(g) < L}` is realizable.
*Proof.* (⇐) trivial. (⇒) Let `g ∈ CERT`, `real(g)`. `CERT` is finite, so a
minimal `h ≤ g` in `CERT` exists; by Lemma B `real(h)`. ∎

Interpretation: a minimal element reads, at every consumer, the **oldest
producer that still keeps the certificate** — the loosest precedence, hence the
most schedulable candidates. The candidates to hand to the exact
schedulability check (contention, link slots) are this antichain, not `CERT`
and not the raw space.

**Measured** (`exp_order.py`, 30 chains): raw 21,284 → CERT 1,375 → minimal
64 (0.3 % of raw); in 30/30 instances some minimal element was realizable
whenever any certified realizable graph JLD existed (including the instance
where Lemma B failed).

**Corollary (classification without touching the middle).** With `CERT` an
up-set and `REAL` a down-set:
* every `g ≥ h_min` for a minimal `h_min` is certified;
* every `g ≤ h` for a realizable `h` is realizable;
* the region between a realizable certified element and the top of the lattice
  is entirely "certified"; the region below it is entirely "realizable"; only
  the band that is above some realizable element but not above any certified
  one needs the exact `D*` test.

## 3. Procedure (what the paper would state as the algorithm)

1. Build the edge sets from the windows (as before).
2. Envelope pass: delete dead / impossible ejlds (Lemma 1). Linear in `Σ|S_e|`.
3. Generate the minimal certified antichain from the sink edge backwards:
   for each consumer job take the stalest read that keeps `D^max < L` given the
   downstream choices (the certificate depends on the composed source of each
   sink and the earliest-start propagation only). *Implementation: current code
   obtains the antichain by enumeration on small chains; the direct
   backward construction and its count are the open item.*
4. Check the antichain elements with the exact schedulability test (contention,
   link slots) in order of increasing precedence tightness; the first one that
   passes is a solution of class CERT ∩ REAL.
5. If none passes, the remaining candidates are `POSS \ CERT`; they are searched
   with the suffix-exact branch-and-bound (THEORY.md, Theorem 4) — each visited
   node costs one Bellman–Ford, and pruning uses the exact relaxation, not a
   sum of bounds.

## 4. Relation to the compositional framework

| compositional | here |
| --- | --- |
| Step A: `DA_max^LB(p) + Σ min DA_min^LB − const ≥ L` | Lemma 1: envelope graph, one longest-path pass |
| gjld impossible: `Σ minLB + max Δ − const ≥ L` | `D*(g) ≥ L` (max cycle ratio, exact) |
| gjld certified: `Σ UB − const < L` | `D^max(g) < L` (longest path, exact, tight) |
| histogram convolution counts | freshness lattice: up-set / down-set / antichain |

Every compositional quantity is a relaxation of the corresponding exact graph
quantity (it drops the rows that couple segments), so each test here is at
least as strong; the measured gaps are in `exp_envelope.json`,
`exp_theory.json`, `exp_prune_main.json`.

## 5. The user's main experiment, redone (`exp_prune_main.py`, 09-17)

Identical chain draws to `singlechain_enhanced_n5_10.py` (NONHARM pool, seed 3,
10 chains per N), all edges local, no network, no contention, W = 1,
`L = Σ distinct periods` (α = 1). Exact enumeration when raw ≤ 5·10⁴, otherwise
5,000 uniform samples scaled to raw (a class that shows 0 in a sampled row means
< 1/5000 of raw). Geo-means over the 10 chains, zeros floored to 1.

| N | raw gjld | after envelope | REAL | POSS (D* < L) | CERT (D^max < L) | minimal cert (median, exact chains) | comp. possible | comp. safe |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | 7.7e4 | 3.6e4 (46 %) | 2.1e4 (28 %) | 1.2e4 (16 %) | 3.1e3 (4.0 %) | 1 (max 5) | 3.5e4 (46 %) | 33 |
| 6 | 4.1e4 | 8.6e3 (21 %) | 5.5e3 (13 %) | 3.7e3 (9.0 %) | 1.0e3 (2.4 %) | 1 (max 9) | 1.1e4 (26 %) | 1.2 |
| 7 | 2.2e4 | 3.0e3 (14 %) | 2.3e3 (11 %) | 1.1e3 (5.1 %) | 145 (0.3 %) | 1 (max 6) | 6.7e3 (31 %) | 1 |
| 8 | 1.8e7 | 2.9e6 (16 %) | 9.3e5 (5 %) | 5.7e3 (0.03 %) | 19 (≈0) | 1 | 7.9e6 (43 %) | 1 |

Chains with at least one certified graph JLD: 10/10, 10/10, 9/10, 5/10 (N = 5..8)
against 5/10, 2/10, 1/10, 0/10 for the compositional certificate on the same
graph JLDs.

Reading. (1) The envelope alone, a set-level pass, already leaves fewer graph
JLDs than the compositional *combination-level* possible test (46/21/14/16 %
vs 46/26/31/43 %). (2) The exact classes then cut another 1–2 orders of
magnitude; at N = 8 the latency-possible space is 3·10⁻⁴ of raw. (3) The
certified class exists in almost every chain where the compositional
certificate finds nothing, and its minimal antichain has a handful of
elements — 1 in most chains, at most 9 — which is the set that has to be handed
to the schedulability check.

### 5.1 Network variant (`--net`: random placement on S1/S2/RS, JLD-designated flows through a
random fixed GCL, TG = 5, window 2; same chains, one-shot model)

| N | raw gjld | after envelope | REAL | POSS | CERT | chains with REAL > 0 | chains with CERT > 0 (mine / comp.) | comp. possible |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | 1.4e5 | 4.6e3 | 6.1e3 | 2.1e3 | 446 | 7/10 | 7 / 5 | 6.2e4 (45 %) |
| 6 | 6.1e4 | 47 | 46 | 28 | 10 | 5/10 | 5 / 2 | 1.5e4 (24 %) |
| 7 | 3.1e4 | 59 | 60 | 24 | 1.4 | 3/10 | 1 / 1 | 9.4e3 (30 %) |
| 8 | 4.9e7 | 342 | 315 | 131 | 4.3 | 5/10 | 3 / 0 | 2.0e7 (40 %) |

With the network the envelope pass removes three to five orders of magnitude
(the GCL rows enter the envelope graph directly, chained through the whole
chain) and lands within a factor of about one of the exact realizable count;
the compositional possible test, which ignores the network, still keeps
24–45 % of raw. Note that under the one-shot model (no previous-hyperperiod
reads) 3–7 of 10 chains have no realizable graph JLD at all — the t = 0 effect
already flagged for the GCL tables — and the compositional certificate claims
safe graph JLDs in chains that have none (it is unsound there because it never
looks at the network).
