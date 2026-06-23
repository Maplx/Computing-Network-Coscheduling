"""Harmonic vs NON-harmonic periods: how does compositional JLD pruning behave?

Same machinery as jld_pruning_scaling, but the path periods are cycled from a
pool. We compare a harmonic pool (each period divides the next) against a
non-harmonic pool (pairwise non-dividing), matched to a similar hyper-period.

Note on RTAS: its homogeneous "arrangement" assumes a clean repeating
super-period, which only exists for harmonic pairs. For non-harmonic edges the
(q+1)(q+2)/2 count is only an approximation (q = round(period ratio)); the JLD /
compositional side, being pure release/deadline arithmetic, needs no such
assumption. So we report compositional vs the RAW JLD space (clean) and vs RTAS
(approximate, flagged) side by side.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

from jld_pruning_core import run, cycle_periods, ALPHAS

NS = list(range(5, 16))

POOLS = {
    "harmonic {10,20,40}":      [10, 20, 40],      # HP=40, jobs {4,2,1}
    "non-harmonic {10,15,12}":  [10, 15, 25,40],      # HP=60, pairwise non-dividing
}


def show(title, pool):
    rows = run(lambda n: cycle_periods(n, pool), ns=NS)
    hp = rows[0]["hp"]
    print("\n" + "=" * 104)
    print(f"  {title}   (HP={hp})")
    print("=" * 104)
    head = (f"  {'N':>3} {'edges':>5} {'RTAS~':>10} {'raw JLD':>11} | "
            + " ".join(f"a={a:<4}".rjust(11) for a in ALPHAS))
    print(head); print("  " + "-" * len(head))
    for r in rows:
        cells = " ".join(f"{float(r['comp'][a]):>11.2e}" for a in ALPHAS)
        print(f"  {r['n']:>3} {r['edges']:>5} {r['rtas']:>10.2e} "
              f"{float(r['rawjld']):>11.2e} | {cells}")
    print("\n  ratio compositional / raw JLD  (pruning power; lower = pruned harder)")
    print(f"  {'N':>3} | " + " ".join(f"a={a:<4}".rjust(11) for a in ALPHAS))
    print("  " + "-" * 80)
    for r in rows:
        cells = " ".join(
            f"{(float(r['comp'][a]) / float(r['rawjld'])):>11.2e}" for a in ALPHAS)
        print(f"  {r['n']:>3} | {cells}")
    return rows


def main():
    print("\n########  HARMONIC vs NON-HARMONIC  —  compositional JLD pruning  ########")
    print("  (RTAS~ is approximate for non-harmonic edges; raw JLD & compositional are exact)")
    for title, pool in POOLS.items():
        show(title, pool)
    print("\n" + "=" * 104)


if __name__ == "__main__":
    main()
