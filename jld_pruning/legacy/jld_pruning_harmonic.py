"""HARMONIC single-chain experiment: compositional JLD pruning vs RTAS'20 (no psi=0).

Task structure = one long chain (the whole path) over a HARMONIC "tent" period
path {10,20,40,80} (exponent triangle 0,1,2,3,2,1,...) so every edge is q=2 and
per-edge job counts stay <=8 (HP=80). Sweeps N=5..15 tasks x alpha.
L_E = alpha * sum(all periods on the path).

All the counting is in jld_pruning_core; this file is just the harmonic run + table.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

from jld_pruning_core import ALPHAS, run


def main():
    rows = run()                      # run() defaults to the harmonic tent path
    print("\n" + "=" * 112)
    print("  COMPOSITIONAL JLD PRUNING (slide procedure: budget windows + combination B&B) "
          "vs RTAS'20 (no psi=0)")
    print("  HARMONIC tent path {10,20,40,80}, q=2; chain = full path; L_E = alpha * sum(periods)")
    print("=" * 112)

    print("\n  ABSOLUTE CANDIDATE COUNT")
    head = (f"  {'N':>3} {'edges':>5} {'RTAS':>10} {'raw JLD':>12} | "
            + " ".join(f"a={a:<4}".rjust(11) for a in ALPHAS))
    print(head); print("  " + "-" * len(head))
    for r in rows:
        cells = " ".join(f"{float(r['comp'][a]):>11.2e}" for a in ALPHAS)
        print(f"  {r['n']:>3} {r['edges']:>5} {r['rtas']:>10.2e} "
              f"{float(r['rawjld']):>12.2e} | {cells}")

    print("\n  RATIO  compositional / RTAS   (<1 => our method yields FEWER candidates)")
    head2 = f"  {'N':>3} | " + " ".join(f"a={a:<4}".rjust(11) for a in ALPHAS)
    print(head2); print("  " + "-" * len(head2))
    for r in rows:
        cells = " ".join(f"{(float(r['comp'][a]) / r['rtas']):>11.2e}" for a in ALPHAS)
        print(f"  {r['n']:>3} | {cells}")
    print("=" * 112)


if __name__ == "__main__":
    main()
