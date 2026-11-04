"""How much can SET-LEVEL pruning ever remove, and how close does the envelope get?

Small chains, every graph JLD enumerated (ground truth via the exact calculus):
  oracle_dead(e)  = ejlds of edge e that appear in NO deadline-feasible gjld
  oracle_imp(e)   = ejlds that appear in NO latency-possible gjld (D* < L)
  oracle_cert(e)  = ejlds that appear in >= 1 certified gjld (D^max < L)
against the three set-level tests that never enumerate:
  stepA           = the compositional Step-A deletion (junction-aware, sink semantics)
  env_dead / env_imp   = envelope graph infeasible / envelope D* >= L
  wit_cert        = freshest-completion witness has D^max < L
Semantics: one-shot, local register (implicit), remote designated flows via GCL
(contention-free), no CU contention, W = 1, L = sum of distinct periods.
-> figures/exp_envelope.json"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

import itertools
import json
import random
import time
from dataclasses import replace

from ejld_core import EJLD, EPS, build_ejld_set, count_ejlds
from cosynth import draw_chain_instance
from dacalc import DAGraph
from envelope import EnvGraph, classify_edge, windows_of

POOLS = {"[10,20,30]": [10, 20, 30], "[10,30,50,100]": [10, 30, 50, 100]}
NS = [3, 4, 5]
REPS = int(_sys.argv[1]) if len(_sys.argv) > 1 else 5
SET_CAP, RAW_CAP = 300, 6000
SEED = 71
OUT = _Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def step_a(inst, sets, L):
    """Compositional Step-A deletion per edge (sink semantics, junction-aware)."""
    ne = len(inst.edges)
    ej = [[EJLD(inst.data_edge(e), tuple(r)) for r in sets[e]] for e in range(ne)]
    set_min = [min(p.da_min_lb for p in ej[e]) for e in range(ne)]
    junc = sum(inst.wc[t] for t in range(1, ne))            # junction term = W_c under "sink"
    out = []
    for e in range(ne):
        others = sum(set_min[e2] for e2 in range(ne) if e2 != e)
        out.append([p.da_max_lb + others - junc >= L - EPS for p in ej[e]])
    return out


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
                sets = [[list(p.reads) for p in build_ejld_set(inst.data_edge(e))] for e in range(n - 1)]
                raw = 1
                for s in sets:
                    raw *= len(s)
                if raw > RAW_CAP:
                    continue
                L = inst.chains[0][1]
                ne = n - 1
                t0 = time.perf_counter()
                # ---- oracle over all gjlds ------------------------------------------
                in_real = [set() for _ in range(ne)]
                in_poss = [set() for _ in range(ne)]
                in_cert = [set() for _ in range(ne)]
                n_real = n_poss = n_cert = 0
                for combo in itertools.product(*[range(len(s)) for s in sets]):
                    sigma = [sets[e][combo[e]] for e in range(ne)]
                    g = DAGraph(inst, sigma, comm="implicit", net="gcl")
                    d, _ = g.dastar()
                    if d is None:
                        continue
                    n_real += 1
                    for e in range(ne):
                        in_real[e].add(combo[e])
                    if d < L:
                        n_poss += 1
                        for e in range(ne):
                            in_poss[e].add(combo[e])
                    _wr = g.worst_da()
                    U = None if _wr is None else _wr[0]
                    if U is not None and U < L:
                        n_cert += 1
                        for e in range(ne):
                            in_cert[e].add(combo[e])
                t_oracle = time.perf_counter() - t0
                # ---- set-level tests --------------------------------------------------
                t0 = time.perf_counter()
                win = windows_of(inst)
                sa = step_a(inst, sets, L)
                env = [classify_edge(inst, win, e, sets[e], L, net="gcl") for e in range(ne)]
                t_env = time.perf_counter() - t0
                per_edge = []
                viol = []
                for e in range(ne):
                    m = len(sets[e])
                    o_dead = m - len(in_real[e])
                    o_imp = m - len(in_poss[e])
                    o_cert = len(in_cert[e])
                    e_dead = sum(1 for d, _, _ in env[e] if d)
                    e_imp = sum(1 for _, i, _ in env[e] if i)
                    w_cert = sum(1 for _, _, c in env[e] if c)
                    s_del = sum(sa[e])
                    for k in range(m):
                        d, i, c = env[e][k]
                        if d and k in in_real[e]:
                            viol.append(("env_dead", e, k))
                        if i and k in in_poss[e]:
                            viol.append(("env_imp", e, k))
                        if c and k not in in_cert[e]:
                            viol.append(("wit_cert", e, k))
                        if sa[e][k] and k in in_poss[e]:
                            viol.append(("stepA", e, k))
                    per_edge.append(dict(size=m, o_dead=o_dead, o_imp=o_imp, o_cert=o_cert,
                                         env_dead=e_dead, env_imp=e_imp, wit_cert=w_cert, stepA=s_del))
                row = dict(pool=pname, n=n, per=per, ecu=inst.ecu, remote=inst.n_remote(), L=L,
                           raw=raw, n_real=n_real, n_poss=n_poss, n_cert=n_cert,
                           edges=per_edge, viol=viol, t_oracle=t_oracle, t_env=t_env)
                rows.append(row)
                print(f"{pname} N={n} per={per} rem={row['remote']} L={L}: raw={raw} real={n_real} "
                      f"poss={n_poss} cert={n_cert} | per edge [size o_dead/env_dead/stepA | "
                      f"o_imp/env_imp | o_cert/wit_cert]: " + "  ".join(
                          f"[{x['size']} {x['o_dead']}/{x['env_dead']}/{x['stepA']} | {x['o_imp']}/{x['env_imp']} | "
                          f"{x['o_cert']}/{x['wit_cert']}]" for x in per_edge)
                      + f" viol={len(viol)} ({t_oracle:.0f}s oracle, {t_env:.1f}s env)", flush=True)
                done += 1
            (OUT / "exp_envelope.json").write_text(json.dumps(rows, indent=1))
    print("done")


if __name__ == "__main__":
    main()
