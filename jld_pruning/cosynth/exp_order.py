"""Structure of the gjld space under the FRESHNESS order (g <= g' iff every read of
g' is at least as fresh as in g), checked on fully enumerated small chains:

  (1) is the CERTIFIED class (D^max < L) an up-set?      (fresher stays certified)
  (2) is the REALIZABLE class (deadline-feasible) a down-set?  (staler stays realizable)
      -- expected to fail sometimes under the local-register overwrite constraint
  (3) is the POSSIBLE class (D* < L) an up-set / down-set / neither?
  (4) |minimal elements of the certified up-set| vs |certified| vs raw, and: whenever
      some certified gjld is realizable, is some MINIMAL certified gjld realizable?
Same semantics as exp_envelope (one-shot, local register, designated flows via GCL,
no contention, W = 1, L = sum of distinct periods).
-> figures/exp_order.json"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import itertools
import json
import random
from dataclasses import replace

from ejld_core import build_ejld_set, count_ejlds
from cosynth import draw_chain_instance
from dacalc import DAGraph

POOLS = {"[10,20,30]": [10, 20, 30], "[10,30,50,100]": [10, 30, 50, 100]}
NS = [3, 4, 5]
REPS = int(_sys.argv[1]) if len(_sys.argv) > 1 else 5
SET_CAP, RAW_CAP = 300, 6000
SEED = 71
OUT = _Path(__file__).resolve().parent / "figures"


def leq(g, h):
    """g <= h in the freshness order (pointwise reads)."""
    return all(a <= b for ra, rb in zip(g, h) for a, b in zip(ra, rb))


def main():
    rng = random.Random(SEED)
    rows = []
    for pname, pool in POOLS.items():
        for n in NS:
            done, tries = 0, 0
            while done < REPS and tries < 400:
                tries += 1
                per = [rng.choice(pool) for _ in range(n)]
                inst = draw_chain_instance(per, rng)
                inst = replace(inst, cu=tuple(f"own{t}" for t in range(n)))
                if any(count_ejlds(inst.data_edge(e)) > SET_CAP for e in range(n - 1)):
                    continue
                sets = [[tuple(p.reads) for p in build_ejld_set(inst.data_edge(e))] for e in range(n - 1)]
                raw = 1
                for s in sets:
                    raw *= len(s)
                if raw > RAW_CAP:
                    continue
                L = inst.chains[0][1]
                G = []                              # (gjld, real, poss, cert)
                for combo in itertools.product(*sets):
                    g = DAGraph(inst, [list(r) for r in combo], comm="implicit", net="gcl")
                    d, _ = g.dastar()
                    real = d is not None
                    poss = real and d < L
                    cert = False
                    if real:
                        wr = g.worst_da()
                        cert = wr is not None and wr[0] < L
                    G.append((combo, real, poss, cert))
                n_real = sum(1 for _, r, _, _ in G if r)
                if n_real == 0:
                    continue
                # order checks (pairwise, small instances)
                up_cert = down_real = up_poss = down_poss = 0
                pairs = 0
                for (g, rg, pg, cg) in G:
                    for (h, rh, ph, ch) in G:
                        if g is h or not leq(g, h):
                            continue
                        pairs += 1
                        if cg and rh and not ch:
                            up_cert += 1                # certified g, fresher REALIZABLE h not certified
                        if rh and not rg:
                            down_real += 1              # realizable h, staler g not realizable
                        if pg and not ph:
                            up_poss += 1
                        if ph and not pg:
                            down_poss += 1
                cert_set = [g for g, _, _, c in G if c]
                minimal = [g for g in cert_set if not any(h is not g and leq(h, g) for h in cert_set)]
                real_set = {g for g, r, _, _ in G if r}
                cert_real = [g for g in cert_set if g in real_set]
                min_real = [g for g in minimal if g in real_set]
                poss_set = [g for g, _, p, _ in G if p]
                n_cert = len(cert_set)
                row = dict(pool=pname, n=n, per=per, remote=inst.n_remote(), L=L, raw=raw,
                           n_real=n_real, n_poss=len(poss_set), n_cert=n_cert,
                           n_min_cert=len(minimal), n_cert_real=len(cert_real), n_min_real=len(min_real),
                           pairs=pairs, viol_up_cert=up_cert, viol_down_real=down_real,
                           viol_up_poss=up_poss, viol_down_poss=down_poss)
                rows.append(row)
                print(f"{pname} N={n} per={per} rem={row['remote']}: raw={raw} real={n_real} poss={len(poss_set)} "
                      f"cert={n_cert} minimal-cert={len(minimal)} | cert&real={len(cert_real)} "
                      f"minimal&real={len(min_real)} | order viol: cert-upset {up_cert}/{pairs} "
                      f"real-downset {down_real} poss-up {up_poss} poss-down {down_poss}", flush=True)
                done += 1
            (OUT / "exp_order.json").write_text(json.dumps(rows, indent=1))
    print("done")


if __name__ == "__main__":
    main()
