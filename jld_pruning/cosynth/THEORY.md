# A difference-constraint calculus for job-level dependencies

Draft of the theory chapter (09-15). Code: `dacalc.py`; validation: `exp_theory.py`,
`dacalc.py __main__`, the GCL check in the session log. Everything below is on
the integer time grid, implicit deadlines `d = r + T`, phase 0, one hyperperiod
`H`, periodic steady state (assumption A5), non-preemptive jobs that execute for
exactly `C` (A2 with `f = s + C`; a job that may finish earlier only makes every
age smaller, so all bounds stay sound for `f ≤ s + C`).

## 0. Objects

* Task `τ_t = (T_t, C_t)`, jobs `J_{t,k}`, `k ∈ ℤ`, release `r_{t,k} = kT_t`,
  deadline `d_{t,k} = (k+1)T_t`. Job `k < 0` or `k ≥ n_t = H/T_t` is the periodic
  copy of `J_{t, k mod n_t}` shifted by `⌊k/n_t⌋·H` (A5).
* Data edge `e = (p, c)`; edge JLD `σ_e : {0..n_c−1} → ℤ`, order-preserving;
  graph JLD `g = (σ_e)_e`.
* Realization `S` of `g`: start times `s_{t,k}` with (R) `r ≤ s`, (D) `s + C ≤ d`,
  (O) `s_{t,k+1} ≥ s_{t,k} + C_t`, (P) `s_{c,l} ≥ a_e(σ_e(l))` where
  `a_e(i) = s_{p,i} + C_p` on a local edge and `a_e(i) = Γ_e(s_{p,i} + C_p)` on a
  remote edge, `Γ_e` the contention-free traversal of the fixed GCL along the
  manual route (earliest window start ≥ t per hop, store-and-forward). Under
  implicit communication add (I) `s_{c,l} ≤ a_e(σ_e(l)+1)`.
* Chain `E = ⟨τ_1 … τ_N⟩`, sink job `m`, backward chain
  `bc_g(m) = (i_1, …, i_N = m)` with `i_q = σ_{e_q}(i_{q+1})`.
  Data age (sink semantics) `DA_g(m, S) = s_{N,m} + C_N − s_{1,i_1}`;
  `D_g(S) = max_m DA_g(m, S)`; `D*(g) = min_S D_g(S)` over realizations
  (`+∞` if none). The "next" semantics replaces `s_{N,m} + C_N` by
  `s_{N,m+1} + C_N`; reaction time replaces the sink by the first reacting job.
  Every metric used here is a **difference of two job start times along a chain
  fixed by `g`**; that is the only property the calculus needs.

## 1. Theorem 1 — realizations with a bound form a difference-constraint system

Fix `g` and a bound `D`. Introduce a node `z` (value `0`) and one node per job of
the hyperperiod. Every constraint of a realization is of the form
`x_j ≥ φ(x_i)` with `φ` monotone non-decreasing:

| constraint | edge | weight / map |
| --- | --- | --- |
| (R) | `z → (t,k)` | `r_{t,k}` |
| (D) | `(t,k) → z` | `−(d_{t,k} − C_t)` |
| (O) | `(t,k) → (t,k+1)` | `C_t` |
| (P) local | `(p, i mod n_p) → (c,l)` | `C_p + ⌊i/n_p⌋·H` |
| (P) remote | same | `t ↦ Γ_e(t + C_p) + ⌊i/n_p⌋·H` (monotone map) |
| (I) | `(c,l) → (p, (i+1) mod n_p)` | `−C_p − ⌊(i+1)/n_p⌋·H` |
| (A) age of sink `m` | `(N,m) → (1, i_1 mod n_1)` | `C_N − ⌊i_1/n_1⌋·H − D` |

**Theorem 1.** `g` has a realization with `D_g(S) ≤ D` iff the system
`x_j ≥ φ_{ij}(x_i)`, `x_z = 0` is satisfiable. The set of solutions is a lattice;
its least element is computed by Kleene iteration from `x = (0, −∞, …)` (=
Bellman–Ford in longest-path form when all maps are additive) and is the ASAP
realization; the greatest element (ALAP) is symmetric. In the additive case the
system is satisfiable iff the constraint graph has no positive cycle; with the
GCL maps, iff Kleene iteration converges without raising `x_z` above `0`.

*Proof.* (⇒) a realization satisfies every row by definition. (⇐) every row is a
realization constraint. Lattice: constraints `x_j ≥ φ(x_i)` with monotone `φ`
are closed under pointwise max and min; Knaster–Tarski gives the least fixed
point of `x ↦ max(x, Φ(x))`, Kleene iteration reaches it on a finite integer
grid because `x` is bounded above by (D). The additive positive-cycle criterion
is the classical one; with absolute GCL windows a solution is not
translation-invariant, so `x_z` is pinned to `0` and a raise of `x_z` witnesses
a positive cycle through `z`. ∎

Complexity: one Kleene pass is `O(|V|·|E|)`; `|V| = 1 + Σ_t n_t`,
`|E| = O(Σ_t n_t + Σ_e n_c + Σ_E n_N)`. Measured: 0.6–1.7 ms per graph JLD on the
N=3..4 instances, 20× faster than a fixed-σ CP-SAT solve.

## 2. Theorem 2 — the realizable data age is a maximum cycle ratio

In the additive case, write every (A) edge as `w_A − D` with fixed part `w_A`
and one unit of `D`. For a cycle `c` let `w(c)` be its total fixed weight and
`k(c) ≥ 0` its number of (A) edges.

**Theorem 2.** `D*(g) = max { ⌈w(c)/k(c)⌉ : c cycle with k(c) ≥ 1 }`, and
`D*(g) = +∞` iff some cycle with `k(c) = 0` is positive (deadline-infeasible
regardless of the age bound).

*Proof.* By Theorem 1, `D` is realizable iff every cycle has `w(c) − k(c)·D ≤ 0`,
i.e. `D ≥ w(c)/k(c)` for every `c` with `k ≥ 1`, and `w(c) ≤ 0` for `k = 0`.
Integrality of the grid gives the ceiling. ∎

Consequences (the part that explains the compositional framework):

* **k = 1 cycles.** A cycle with one age edge leaves sink `m`, reaches the
  source of `bc_g(m)` and returns to `m` along a *forward* path made of (R)/(D)
  through `z`, (O), (P) and (I) edges. Its ratio is `EF(m) − LS(i_1)` where
  `EF`/`LS` are earliest finish / latest start *in the whole graph*. The
  per-edge and per-pair lower bounds of the compositional framework are the
  ratios of the sub-family of k = 1 cycles whose forward path stays inside one
  segment (one edge, resp. two edges) and touches at most one same-task
  predecessor. Hence `LB_edge ≤ LB_pair ≤ D*`, with equality exactly when the
  critical cycle lies inside the segment.
* **k ≥ 2 cycles.** Two sinks `m, m'` are coupled when the forward path from
  `src(m)` reaches `m'` (through (O) or shared junction jobs) and the forward
  path from `src(m')` reaches `m`. Their ratio `(w_1 + w_2)/2` can exceed both
  single-chain ratios and no per-segment sum of one chain can express it. On
  the instances measured so far such a cycle was never the critical one (see
  the empirical note under Theorem 4).
* **Interior pivots.** A cycle needs an (A) edge to carry `D`; an (A) edge exists
  only for a *sink* job. A "pivot" segment chain whose consumer job is not on
  any `bc_g(m)` contributes no (A) edge, so its `EF − LS` is not a cycle ratio of
  the graph — that is precisely the unsound interior-pivot term measured in
  `exp_groundtruth2` (617/1702 over-bounded graph JLDs).

## 3. Theorem 3 — induced dominance

For a realization `S` (any start times satisfying (R),(D),(O) and, on remote
edges, the frames actually sent) define the induced reads
`σ^S_e(l) = max { i : a_e(i) ≤ s_{c,l} }`.

**Theorem 3.** (i) `g^S = (σ^S_e)_e` is order-preserving and `S` is a realization
of `g^S`. (ii) For every `g` realized by `S` and every sink `m`,
`DA_{g^S}(m, S) ≤ DA_g(m, S)`. Hence `D*(g^S) ≤ D_g(S)` and
`min_g D*(g) = min_S D_{g^S}(S)`: the JLD is an *output* of the schedule, and only
induced graph JLDs need to be considered.

*Proof.* (i) `a_e(i)` is non-decreasing in `i` by (O) and monotonicity of `Γ_e`,
and `s_{c,l}` is non-decreasing in `l`, so the maximiser is non-decreasing; (P)
holds by definition of the maximiser. (ii) Induction along the chain from the
sink: `σ^S_e(i_{q+1}) ≥ σ_e(i_{q+1})` because `σ_e(i_{q+1})` satisfies
`a_e(·) ≤ s` and `σ^S` is the maximum; the induction step needs
`j ≥ j' ⇒ σ^S_e(j) ≥ σ_e(j')`, which follows from order preservation of `σ_e`
and the base inequality applied at `j`. So `i^S_1 ≥ i_1`, and by (O)
`s_{1,i^S_1} ≥ s_{1,i_1}`, giving a smaller or equal age with the same sink
finish. ∎

Remark. Under implicit communication `σ^S` is *the* read; under per-dependency
buffering (A6) any older read is legal but dominated. In a time-triggered
setting the enumeration of graph JLDs is therefore redundant; a chosen JLD is
only a *robustness* device against run-time scheduling variation (e.g. EDF with
early completions), and there Theorem 1 applies with the run-time order fixed.

## 4. Theorem 4 — monotone relaxations and exact partial evaluation

Let `G(g)` be the constraint graph. For a partial assignment `P` (a subset of
edges with their `σ_e` chosen) let `G(P)` contain (R),(D),(O), the (P)/(I) rows of
the chosen edges, and for every sink `m` the (A) edge to the *last job reached*
when walking `bc(m)` backwards through chosen edges only (a sub-chain age).

**Theorem 4.** (i) `D*(·)` is monotone non-decreasing under adding constraints.
(ii) For every completion `g ⊇ P`, `D*(P) ≤ D*(g)`, where `D*(P)` is the max cycle
ratio of `G(P)`. (iii) If the chosen edges form the suffix `e_{a}, …, e_{N−1}`
of the chain, every sub-chain age is pointwise `≤` the full age minus
`Σ_{q<a} C_q` (each unassigned edge separates its producer's execution from its
consumer's start), so `D*(P) + Σ_{q<a} C_q ≤ D*(g)`: admissible, and tight on
that relaxation. (iv) For the suffix of length `w`, the bounds are
non-decreasing in `w` and equal `D*(g)` at `w = N − 1`.

*Proof.* (i),(ii): adding rows can only add cycles. (iii): along a backward chain
`s_{q+1, i_{q+1}} ≥ s_{q, i_q} + C_q` by (P) (and `Γ_e(t) ≥ t`), so the source
start of the sub-chain exceeds the full source start by at least `Σ_{q<a} C_q`;
the shifted sub-chain (A) row is therefore implied by the full (A) row, for the
same schedule; minimising over schedules preserves the inequality. (iv)
immediate from (ii)–(iii). ∎

Empirical note (12 instances, 6,000 graph JLDs, buffered and implicit
communication, `exp_theory` / session log): the critical cycle at `D* − 1` had
`k = 1` in every case. Multi-sink cycles exist in the model but did not decide
the optimum on these instances; what the compositional bounds miss is not
`k ≥ 2` but the forward path of the single-sink cycle leaving its segment.

This turns the "coarser segmentation" knob of the compositional framework into
a single exact object: the compositional per-segment bound is a *further
relaxation* of `G(P_w)` (it also drops (O) edges outside the segment and the
`z`-paths through other jobs), so `LB_comp(w) ≤ D*(P_w) ≤ D*(g)` for every `w`.

Search. Assigning edges from the sink backwards and pruning a node when
`D*(P) ≥ best` (or `≥ L`) is a branch-and-bound whose bound is exact on the
relaxation it evaluates; `exp_theory.py` measures its node count against the raw
space and cross-checks its optimum against CP-SAT.

## 5. Theorem 5 — the worst-case data age of a JLD is a longest path (exact certificate)

The compositional framework's *certificate* ("every deadline-feasible
realization of `g` meets the bound") is `Σ_seg UB_seg − junction constants`.
Its exact counterpart: let `G⁻(g)` be the constraint graph of Theorem 1
**without** the (A) rows (deadline-feasible realizations, no age bound).

**Theorem 5.** For every sink job `m` of every chain,
`max_S DA_g(m, S) = C_N − ⌊i_1/n_1⌋·H − ℓ(m → src(m))`, where `ℓ` is the longest
path in `G⁻(g)` (additive rows; a GCL map is replaced by the zero delay, which
keeps the value an upper bound and is exact for local edges), and the maximum
is attained. Consequently `g` is latency-safe for bound `L` iff
`max_m (that value) < L`, and this test is tight.

*Proof.* Over the solution polytope of a difference-constraint system
`x_j ≥ x_i + w`, the maximum of `x_j − x_i` equals the longest `i → j` … in the
standard shortest-path form `x_a − x_b ≤ c ⟺ b → a (c)` the maximum of
`x_t − x_s` is the shortest `s → t` distance and is attained (Bellman–Ford
potentials); our rows are the same system with negated orientation, so
`max (x_snk − x_src) = −ℓ(snk → src)`; add the constant part of the age. ∎

Measured (587 graph JLDs, 6 chains, N = 3–4): 0 mismatches against a CP-SAT
maximisation per sink; 0.16 ms per graph JLD; the compositional per-edge
certificate is looser by 18–118 ms (mean 51) on chains whose Σ(distinct periods)
is 40–60, i.e. by about one full α. With Theorem 2 this gives, per graph JLD,
the exact **interval** `[D*(g), D^max(g)]` of realizable worst-case ages.

Set-level use. The compositional certificate is minimised by the freshest
graph JLD (pointwise argument), but the freshest graph JLD is frequently
*dead* (no deadline-feasible realization at all: 18/30 random chains in the
session check), so a compositional "latency-safe exists" answer can rest on a
candidate with no realization. The exact certificate has no pointwise
minimiser; "does a latency-safe graph JLD exist" is `min_g D^max(g) < L`,
searched with the same sink-to-source branch-and-bound as Theorem 4, using
`D*(P) + Σ C` (which lower-bounds `D^max` because `D* ≤ D^max`) as the bound.

## 6. What is *not* claimed

* Resource contention (a computing unit shared by several tasks, or frames
  contending for a link) is a disjunctive constraint; Theorems 1–4 hold for every
  *fixed* processing order (order edges become (O)-type rows) but do not
  decide the order. That choice is left to the solver or to the run-time
  policy (EDF), as in the rest of the repository.
* The theorems are stated for chains; a DAG is the union of its chains and
  every row above is still a monotone constraint, so Theorem 1 and 4(i)–(ii)
  apply verbatim; the suffix argument of 4(iii) needs the chosen edges to be
  downward-closed towards the sinks.

## 6. What the calculus does NOT do (09-16, measured)

Theorem 3 suggests a descent that never enumerates graph JLDs: schedule -> induced
reads -> optimal schedule for that JLD (T1/T2) -> induced reads -> ... ; by T3 the
value is monotone non-increasing and the loop terminates. Measured on the 36
chains of `exp_theory` (no contention, network ignored), starting from the
release-ASAP schedule and stepping with the ALAP realization (greatest lattice
element): it converges in 2-3 steps to a LOCAL optimum that equals the CP-SAT
global optimum on 14/36 chains and is far above it on the rest (e.g. 202 vs 6,
283 vs 8). Stepping with the ASAP realization or alternating does not help. So:
per-JLD evaluation and the bounds of T4 are exact and polynomial, the search over
JLDs / schedules is not solved by the calculus alone -- it is done by the
sink-to-source B&B (exact bounds, exponential worst case, 286 nodes vs 7.6e3 at
N=8) or by the CP model. Whether the contention-free single-chain optimum is
polynomial is open.

## 7. Freshness order and the minimal certified antichain (09-16)

Order graph JLDs pointwise by freshness: `g ≤ h` iff `σ^g_e(l) ≤ σ^h_e(l)` for all
`e, l`. Under designated-flow / buffered semantics (no overwrite rows):

* **Lemma A (certified is an up-set).** If `g` is certified and `h ≥ g` is
  realizable then `h` is certified: fresher reads only move every composed
  source later (`ES(src)` larger) and add no upper-bound rows, so `D^max` can
  only decrease.
* **Lemma B (realizable is a down-set).** If `h` is realizable and `g ≤ h` then
  `g` is realizable: staler reads only weaken precedence rows (`avail(σ)` is
  non-decreasing in `σ`); the realization of `h` realizes `g`.
* **Theorem 6.** A certified realizable graph JLD exists iff some minimal
  element of the certified up-set is realizable. (Take `g` certified and
  realizable; a minimal `h ≤ g` exists in the finite up-set; B makes `h`
  realizable.) The candidates to check are therefore the antichain of minimal
  certified elements: "every read as stale as possible while still certified".

Measured (`exp_order.py`, 30 chains, register semantics on local edges): A holds
up to 8 pairs, B up to one instance (408 pairs), both caused by the overwrite
row; the theorem's conclusion held in 30/30 instances; raw 21,284 → certified
1,375 → minimal 64. Open: non-enumerative generation and counting of the
minimal antichain (per-sink source thresholds, backward stalest-read
construction), and the exact treatment of the overwrite row.
