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
