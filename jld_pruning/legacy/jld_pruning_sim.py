"""Simulation: how many JLD-pattern combination candidates does the
compositional-pruning method produce, vs RTAS'20 (no psi=0)?

Run on the three large-HP ladder benchmark cases (5/6/7 tasks).

ASSUMPTIONS (flagged — these are my guesses, to be confirmed with the user):
  * MDA-hat(e, p_e) = max over consumers C_j that read a producer of
        d(C_j) - r(P_{i(j)})          (release-to-deadline span; None reads = 0)
  * L_E (scheme a) = sum of periods of the tasks on the chain.
  * Producer-feasibility (slide 8):  r(P_i)+WCET(P_i) < d(C_j)-WCET(C_j).
  * Consumer trichotomy:
        impossible -> no usable producer -> reads None (forced).
        mandatory  -> some producer guaranteed done before release
                      (d(P_i) <= r(C_j)) -> must read; window [P_old, P_latest].
        optional   -> usable but none guaranteed -> window [P_old, P_latest] + None.
  * Order-preserving JLD: producer indices non-decreasing along consumers
    (None positions are skipped in the monotonic subsequence).

Counts the SURVIVORS after the per-edge budget filter (per-consumer window),
which is an UPPER BOUND on the final count (combination-level B&B would reduce
it further; not applied here).
"""

from __future__ import annotations

import dataclasses
import sys
from math import comb, floor
from pathlib import Path

_JLD = Path(__file__).resolve().parent.parent    # jld_pruning/ (for jld_pruning_core)
_REPO = _JLD.parent                              # repo root (for multirate_dag*)
for _p in (_REPO, _JLD):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from multirate_dag.models import hyperperiod
from multirate_dag_graph.waters import generate_connected_tasks
from jld_pruning_core import rtas_arrangement_count   # faithful eqs 11-16 count

EPS = 1e-9
NPROC = 4
CASES = [5, 6, 7]


def scale_utilization(tasks, nproc, target_frac=0.6):
    total = sum(t.wcet / t.period for t in tasks)
    cap = target_frac * nproc
    if total <= cap or total == 0:
        return tasks
    s = cap / total
    return [dataclasses.replace(t, wcet=t.wcet * s, bcet=t.bcet * s) for t in tasks]


def _rel_deadline(t):
    d = getattr(t, "rel_deadline", None)
    return float(d) if d else float(t.period)


def consumer_windows(Tp, Tc, Dp, Dc, Wp, Wc, n_p, m_c, B_e):
    """For each consumer j return (lo, hi, mandatory, impossible).

    hi = P^latest (newest usable producer index), lo = P^oldest (budget floor)."""
    out = []
    for j in range(m_c):
        rC = j * Tc
        dC = j * Tc + Dc
        # P^latest: largest i with i*Tp + Wp < dC - Wc
        hi = floor((dC - Wc - Wp) / Tp - EPS)
        hi = min(hi, n_p - 1)
        impossible = hi < 0
        # mandatory: exists i with i*Tp + Dp <= rC
        guar = floor((rC - Dp) / Tp + EPS)
        mandatory = (not impossible) and guar >= 0
        # P^oldest from budget: smallest i with dC - i*Tp < B_e
        if B_e == float("inf"):
            lo = 0
        else:
            lo = floor((dC - B_e) / Tp + EPS) + 1
        lo = max(0, lo)
        out.append((lo, hi, mandatory, impossible))
    return out


def count_patterns(windows, n_p):
    """# order-preserving JLD patterns given per-consumer windows."""
    # dp[last] = count; last = -1 means no producer chosen yet
    dp = {-1: 1}
    for lo, hi, mandatory, impossible in windows:
        new = {}
        for last, cnt in dp.items():
            if impossible:
                new[last] = new.get(last, 0) + cnt
                continue
            if not mandatory:                       # optional: read None
                new[last] = new.get(last, 0) + cnt
            a = lo if last < 0 else max(lo, last)   # monotonic non-decreasing
            for i in range(a, hi + 1):
                new[i] = new.get(i, 0) + cnt
        dp = new
    return sum(dp.values())


def mda_min_edge(Tp, Tc, Dp, Dc, Wp, Wc, n_p, m_c):
    """Min possible edge MDA = max over MANDATORY consumers of (d(C_j)-r(P^latest))."""
    wins = consumer_windows(Tp, Tc, Dp, Dc, Wp, Wc, n_p, m_c, float("inf"))
    best = 0.0
    for j, (lo, hi, mandatory, impossible) in enumerate(wins):
        if mandatory:
            age = (j * Tc + Dc) - hi * Tp           # freshest usable producer
            best = max(best, age)
    return best


def edge_dir(e, per):
    Tp, Tc = per[e.producer], per[e.consumer]
    return e.producer, e.consumer, Tp, Tc


def run_case(nt, alpha=1.0, verbose=True):
    tasks, edges, chains = generate_connected_tasks(nt, 3, ladder=True,
                                                    base_period=10.0, seed=1)
    tasks = scale_utilization(tasks, NPROC)
    tb = {t.name: t for t in tasks}
    per = {t.name: t.period for t in tasks}
    hp = hyperperiod(tasks)

    # edge params
    einfo = {}
    for e in edges:
        p, c = e.producer, e.consumer
        Tp, Tc, Dp, Dc = per[p], per[c], _rel_deadline(tb[p]), _rel_deadline(tb[c])
        Wp, Wc = tb[p].wcet, tb[c].wcet
        n_p, m_c = int(round(hp / Tp)), int(round(hp / Tc))
        q = int(round(max(Tp, Tc) / min(Tp, Tc)))
        mmin = mda_min_edge(Tp, Tc, Dp, Dc, Wp, Wc, n_p, m_c)
        einfo[(p, c)] = dict(Tp=Tp, Tc=Tc, Dp=Dp, Dc=Dc, Wp=Wp, Wc=Wc,
                             n_p=n_p, m_c=m_c, q=q, mda_min=mmin)

    # chains -> edges, and L_E (scheme a, scaled by alpha)
    chain_edges = []
    L = {}
    for ch in chains:
        ce = [(ch.tasks[i], ch.tasks[i + 1]) for i in range(len(ch.tasks) - 1)
              if (ch.tasks[i], ch.tasks[i + 1]) in einfo]
        chain_edges.append((ch.name, ce))
        L[ch.name] = alpha * sum(per[t] for t in ch.tasks)

    # budget B_e = min over chains containing e of (L_E - sum_{e'!=e} mda_min(e'))
    B = {}
    for ekey in einfo:
        budgets = []
        for cname, ce in chain_edges:
            if ekey in ce:
                others = sum(einfo[x]["mda_min"] for x in ce if x != ekey)
                budgets.append(L[cname] - others)
        B[ekey] = min(budgets) if budgets else float("inf")

    # counts
    rtas = naive = feas_raw = comp = 1
    rows = []
    for ekey, info in einfo.items():
        q = info["q"]; n_p = info["n_p"]; m_c = info["m_c"]
        rtas_e = rtas_arrangement_count([info["Tp"], info["Tc"]])   # faithful per-edge (eqs 11-16)
        naive_e = comb(n_p + m_c - 1, m_c)
        wins_inf = consumer_windows(info["Tp"], info["Tc"], info["Dp"], info["Dc"],
                                    info["Wp"], info["Wc"], n_p, m_c, float("inf"))
        feas_e = count_patterns(wins_inf, n_p)
        wins_b = consumer_windows(info["Tp"], info["Tc"], info["Dp"], info["Dc"],
                                  info["Wp"], info["Wc"], n_p, m_c, B[ekey])
        comp_e = count_patterns(wins_b, n_p)
        rtas *= rtas_e; naive *= naive_e; feas_raw *= feas_e; comp *= comp_e
        rows.append((ekey, n_p, m_c, B[ekey], rtas_e, naive_e, feas_e, comp_e))

    if verbose:
        print("=" * 100)
        print(f"CASE {nt} tasks | HP={hp:.0f} | alpha={alpha} | "
              f"chains: {[(n, [e for e in ce]) for n, ce in chain_edges]}")
        print(f"  L_E (scheme a x{alpha}): "
              f"{ {n: round(v,1) for n,v in L.items()} }")
        print(f"  {'edge':>10} {'n_p':>4} {'m_c':>4} {'B_e':>8} | "
              f"{'RTAS':>5} {'naiveJLD':>12} {'feas-raw':>14} {'compositional':>16}")
        for ekey, n_p, m_c, Be, r, na, fe, co in rows:
            be = "inf" if Be == float("inf") else f"{Be:.1f}"
            print(f"  {ekey[0]+'->'+ekey[1]:>10} {n_p:>4} {m_c:>4} {be:>8} | "
                  f"{r:>5} {na:>12.3e} {fe:>14.3e} {co:>16.3e}")
        print(f"  {'TOTAL':>10} {'':>4} {'':>4} {'':>8} | "
              f"{rtas:>5} {float(naive):>12.3e} {float(feas_raw):>14.3e} "
              f"{float(comp):>16.3e}")
    return dict(nt=nt, hp=hp, rtas=rtas, naive=naive, feas_raw=feas_raw, comp=comp)


def main():
    print("\n########  COMPOSITIONAL JLD PRUNING vs RTAS'20 (no psi=0)  ########")
    print("  compositional = survivors after per-edge budget filter "
          "(upper bound; combination-level B&B not applied)\n")
    results = [run_case(nt, alpha=1.0) for nt in CASES]

    print("\n" + "=" * 100)
    print("  SUMMARY (alpha=1.0, L_E = sum of chain periods)")
    print(f"  {'case':>6} {'nodes':>6} | {'RTAS full':>12} {'naive JLD':>14} "
          f"{'feas-raw JLD':>16} {'compositional':>16} {'comp/RTAS':>12}")
    nodes = {5: 31, 6: 63, 7: 127}
    for r in results:
        ratio = float(r["comp"]) / r["rtas"]
        print(f"  {r['nt']:>6} {nodes[r['nt']]:>6} | {r['rtas']:>12,} "
              f"{float(r['naive']):>14.3e} {float(r['feas_raw']):>16.3e} "
              f"{float(r['comp']):>16.3e} {ratio:>12.2e}")

    print("\n" + "=" * 100)
    print("  L_E SENSITIVITY SWEEP (compositional count vs alpha; L_E = alpha * sum periods)")
    alphas = [1.0, 0.7, 0.5, 0.4, 0.3, 0.2]
    print(f"  {'case':>6} | " + " ".join(f"a={a:>4}" .rjust(12) for a in alphas))
    for nt in CASES:
        cells = []
        for a in alphas:
            rc = run_case(nt, alpha=a, verbose=False)
            cells.append(f"{float(rc['comp']):>10.2e}")
        print(f"  {nt:>6} | " + " ".join(c.rjust(12) for c in cells))
    print("=" * 100)


if __name__ == "__main__":
    main()
