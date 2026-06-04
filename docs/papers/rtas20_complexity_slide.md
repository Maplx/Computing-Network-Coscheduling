# Complexity of the RTAS'20 Method (Verucchi et al.)

### One idea: **Total cost = (how many DAGs) × (cost to analyze one DAG)**

```
        TOTAL  =  ( perm_ψ × perm_A )  ×  ( n⁴ )
                   └── # candidate DAGs ──┘   └─ per-DAG ─┘
                       EXPONENTIAL              POLYNOMIAL
```

---

### Term 1 — Number of candidate DAGs  (the bottleneck)

The method enumerates one DAG per **combination of job arrangements**, chosen
independently on every data edge → a **product over edges**:

```
   # DAGs  =  ∏  (Qₑ+1)(Qₑ+2)/2   ≈   ∏ Qₑ²        Qₑ = Tslow / Tfast  (period ratio of edge e)
            edge e                   edge e
```

The paper splits each edge's `Q²` into two factors (eq. 32–33):

| factor | counts | per edge |
|--------|--------|----------|
| `perm_ψ` | how many **parallelism** levels ψ ∈ {0..Q} | ≈ Q |
| `perm_A` | for a fixed ψ, how many **pre / post** splits | ≈ Q |

> Each new edge **multiplies** the count by ≈ Q²  →  **exponential in the number of edges |E|.**

---

### Term 2 — Cost to analyze ONE DAG

`n` = number of job nodes in one hyper-period. Matrix operations on the DAG:

```
   matrix × vector      O(n²)     state / value propagation  (cycle test, longest path, EST/LFT)
   matrix × matrix      O(n³)     Boolean product
   matrix exponentiation O(n⁴)    (T∨I)ⁿ  →  transitive closure        ★ dominates
   ────────────────────────────────────────────────────────────────
   per-DAG analysis  =  O(n⁴)
```

---

### Put together  (eq. 34)

Let **R** = largest period ratio in the task set, **N** = number of tasks  (node count `n ≈ R·N`):

```
        O( perm_ψ × perm_A × n⁴ )  =  O(  R^|E|  ×  R^|E|  ×  (RN)⁴  )  =  O( R^(2|E|) · (RN)⁴ )
```

### Takeaway
- **Exponential in #edges** `R^(2|E|)` — searching all DAGs — is what makes large task sets intractable.
- **Polynomial per DAG** `(RN)⁴` — dominated by the transitive-closure matrix power.
- The exponential search is the price for **jointly** optimizing all chains + data-age + reaction-time + schedulability.

---

# Slide 2 — Extending the Method to Our Problem: Is It Even Possible?

### The bottleneck is the **number of permutations**, not the per-DAG analysis

```
   per-DAG analysis   (RN)⁴     polynomial  →  already cut to O(V+E) by our graph backend
   # candidate DAGs   R^(2|E|)  EXPONENTIAL →  THIS is what blows up        ★
```

> To extend the method to our (TSN co-scheduling) problem, we would need to make this
> exponential permutation count **at least polynomial**. **We do not yet have a way to do
> this** — so the first thing to settle is whether one can even exist.

### Step 1 — Is this problem NP-hard?

- **Formalize it:** choose one job arrangement per data edge to minimize the weighted
  end-to-end latency, subject to schedulability.
- **Attempt an NP-hardness proof** — reduce a known NP-hard problem to it.

### Step 2 — Act on the answer

```
   IF NP-hard   →  no polynomial exact algorithm exists (unless P = NP).
                   A general polynomial method is IMPOSSIBLE — stop chasing it.

   THE REAL QUESTION THEN:  under WHAT conditions is the problem NOT NP-hard,
                            i.e. which restrictions make it polynomially solvable?
```

### Step 3 — Characterize the tractable cases  (open questions, not results yet)

- Single chain only?  •  Edge-disjoint chains (no shared edges)?
- One metric instead of two?  •  Bounded coupling between chains?
- Goal: find the **boundary** between the tractable and the intractable versions.
