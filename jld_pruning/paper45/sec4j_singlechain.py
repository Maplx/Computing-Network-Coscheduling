"""Section 4 (+ junction bounds) on EXACTLY the enhanced experiment's setup.

Same chains as singlechain/singlechain_enhanced_n5_10.py (same pools, seed,
N range, REPS and size guard -> identical draws), same alpha = 1 convention
(L = sum of periods), same table/figure format -- so this table can be read
side by side with the enhanced one.

Classification of a graph JLD under Section 4 with junction-aware constants
(the paper's eqs 9-10 with 2W / 2T replaced by the chosen upstream edge JLD's
junc_span aggregate; "all junctions enhanced" is the default here):
    U4j = sum_e DAmaxUB(p_e) - sum_{e non-last} junc_lb(p_e)   safe   iff U4j < L
    B4j = sum_{e non-last} (DAminLB(p_e) - junc_ub(p_e))
          + DAmaxLB(p_last)                                    pruned iff B4j >= L
    latency-possible = not pruned (superset of latency-safe).
Both are SUMS of per-edge terms, so the counts over the whole graph-JLD space
are exact histogram convolutions -- no gjld enumeration.

Per-chain values cached to figures/sec4j_singlechain_results.json; --replot
re-renders without recomputing.
-> figures/sec4j_singlechain.png (+ _table.png)
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / "singlechain"))

import json
import random
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt

from jld_pruning_core import rtas_arrangement_count
from jld_pruning_singlechain_jld import HARM, NONHARM, SEED, _lcm
from paper45_core import EPS, _edge_data
from singlechain_enhanced_n5_10 import (NS, REPS, SET_CAP, _gmean_floor,
                                        draw_chain)

ALPHA = 1.0
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
RESULTS_JSON = OUT / "sec4j_singlechain_results.json"


def counts_sec4j(per, alpha=ALPHA):
    """(rtas, raw, possible, safe) for one chain via per-edge convolutions."""
    H = _lcm(sorted(set(per)))
    L = alpha * float(sum(per))
    ne = len(per) - 1
    edges = [_edge_data(per[q], per[q + 1], H, SET_CAP) for q in range(ne)]
    raw = 1
    for s in edges:
        raw *= len(s)
    # safe: sum of u_e < L ;  pruned: sum of b_e >= L
    du, db = {0.0: 1}, {0.0: 1}
    for q, s in enumerate(edges):
        last = q == ne - 1
        hu, hb = defaultdict(int), defaultdict(int)
        for _pred, _rows, (mub, mlb, mnlb), _jrows, (jlo, jhi) in s:
            hu[mub - (0.0 if last else jlo)] += 1
            hb[mlb if last else (mnlb - jhi)] += 1
        nu, nb = defaultdict(int), defaultdict(int)
        for a, c in du.items():
            for v, m in hu.items():
                nu[a + v] += c * m
        for a, c in db.items():
            for v, m in hb.items():
                nb[a + v] += c * m
        du, db = nu, nb
    safe = sum(c for a, c in du.items() if a < L - EPS)
    pruned = sum(c for a, c in db.items() if a >= L - EPS)
    assert safe + pruned <= raw
    rtas = float(rtas_arrangement_count(per, psi0=False))
    return rtas, float(raw), float(raw - pruned), float(safe)


def compute_results():
    keys = ("rtas", "raw_gjld", "surv_gjld", "cert_gjld")
    results = {}
    for pool, title in [(HARM, f"HARMONIC pool {HARM}"),
                        (NONHARM, f"NON-HARMONIC pool {NONHARM}")]:
        rng = random.Random(SEED)
        rows = []
        for n in NS:
            acc = {k: [] for k in keys}
            done = 0
            for _ in range(REPS):
                per = draw_chain(pool, n, rng)      # identical draws to enhanced
                if per is None:
                    continue
                for k, v in zip(keys, counts_sec4j(per)):
                    acc[k].append(v)
                done += 1
            rows.append({"n": n, "reps": done, "vals": acc})
            print(f"  [{title.split()[0]}] N={n}: {done} chains done", flush=True)
        results[title] = rows
    RESULTS_JSON.write_text(json.dumps(results, indent=1))
    print(f"results cached to {RESULTS_JSON}")
    return results


POSS_DEF = ("latency-possible gjld = not provably violating any chain bound "
            "under Section 4 + junction (B4j < L); superset of latency-safe")
SAFE_DEF = ("latency-safe gjld = schedulable ⇒ latency OK under Section 4 + "
            "junction (U4j < L); does NOT assert schedulability")
SETUP_DEF = ("same chains as the enhanced experiment (same pools, seed, N, reps, "
             "size guard) — tables are directly comparable cell by cell")


def _agg(r):
    v = r["vals"]
    a = {k: _gmean_floor(xs) for k, xs in v.items()}
    a["frac_safe"] = (sum(1 for c in v["cert_gjld"] if c > 0)
                      / max(len(v["cert_gjld"]), 1))
    a["ratio_poss"] = a["surv_gjld"] / a["raw_gjld"]
    # floor-to-1 geo-mean would fake a tiny ratio when every chain has 0 safe
    a["ratio_safe"] = (a["cert_gjld"] / a["raw_gjld"]) if a["frac_safe"] else 0.0
    a["frac_pruned"] = (sum(1 for s, r0 in zip(v["surv_gjld"], v["raw_gjld"])
                            if s < r0) / max(len(v["raw_gjld"]), 1))
    a["n"] = r["n"]
    a["reps"] = r.get("reps", len(v["cert_gjld"]))
    return a


def main():
    if "--replot" in _sys.argv and RESULTS_JSON.exists():
        results = json.loads(RESULTS_JSON.read_text())
        print(f"re-plotting from {RESULTS_JSON} (no recompute)")
    else:
        results = compute_results()
    results = {t: [_agg(r) for r in rows] for t, rows in results.items()}
    nrep = max(r["reps"] for rows in results.values() for r in rows)

    for title, rows in results.items():
        print(f"\n{title}  (Section 4 + junction; geo-mean over {nrep} chains/N, "
              "zeros floored to 1)")
        print(f"  {'N':>3} {'raw gjld':>10} {'poss gjld':>10} {'safe gjld':>10} "
              f"{'poss/raw':>8} {'safe/raw':>9} {'ch.pruned':>9} {'ch.safe':>8}")
        for r in rows:
            print(f"  {r['n']:>3} {r['raw_gjld']:>10.3e} {r['surv_gjld']:>10.3e} "
                  f"{r['cert_gjld']:>10.3e} {r['ratio_poss']:>8.1%} "
                  f"{r['ratio_safe'] * 100:>8.2g}% {r['frac_pruned']:>9.0%} "
                  f"{r['frac_safe']:>8.0%}")

    # ---- figure (enhanced style) ---------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.2), sharey=True)
    for ax, (title, rows) in zip(axes, results.items()):
        xs = [r["n"] for r in rows]
        ax.plot(xs, [r["rtas"] for r in rows], "s-", color="black", lw=2.4, ms=5,
                label="RTAS'20 job-DAG count")
        ax.plot(xs, [max(r["surv_gjld"], 1.0) for r in rows], "o-", color="#2ca02c",
                lw=2.2, ms=5, label="latency-possible gjld (⊇ latency-safe)")
        ax.plot(xs, [max(r["cert_gjld"], 1.0) for r in rows], "D-", color="#d62728",
                lw=2.2, ms=5,
                label="latency-safe gjld (schedulable ⇒ latency OK)")
        ax.set_yscale("log")
        ax.set_xlabel("chain length N", fontsize=11)
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.set_xticks(xs)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=9, loc="upper left")
    axes[0].set_ylabel("# candidates (log; zeros drawn at 1)", fontsize=11)
    fig.suptitle(f"SECTION 4 + junction: N={NS[0]}..{NS[-1]}, geo-mean over "
                 f"{nrep} chains/N (alpha={ALPHA:g}, L = alpha · sum of periods)",
                 fontsize=12, fontweight="bold")
    fig.text(0.5, -0.09, f"{POSS_DEF}\n{SAFE_DEF}\n{SETUP_DEF}",
             ha="center", fontsize=8.5, style="italic", color="#444444")
    out = OUT / "sec4j_singlechain.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")

    # ---- table (enhanced style) ----------------------------------------------------
    fig2, axes2 = plt.subplots(2, 1, figsize=(11, 6.8))
    for ax, (title, rows) in zip(axes2, results.items()):
        cols = ["N", "raw gjld set", "latency-possible\ngjld",
                "latency-safe\ngjld", "possible\n/ raw", "safe\n/ raw"]
        body = [[str(r["n"]), f"{r['raw_gjld']:.3e}", f"{r['surv_gjld']:.3e}",
                 ("0" if r["frac_safe"] == 0 else f"{r['cert_gjld']:.3e}"),
                 f"{r['ratio_poss']:.1%}",
                 f"{r['ratio_safe'] * 100:.2g}%"] for r in rows]
        tab = ax.table(cellText=body, colLabels=cols, loc="center", cellLoc="center")
        tab.auto_set_font_size(False)
        tab.set_fontsize(9)
        tab.scale(1, 1.5)
        tab.auto_set_column_width(list(range(len(cols))))
        for j in range(len(cols)):
            tab[0, j].set_facecolor("#dbe9f6")
            tab[0, j].set_text_props(fontweight="bold")
            tab[0, j].set_height(tab[0, j].get_height() * 1.6)
        for i in range(1, len(body) + 1):
            if i % 2 == 0:
                for j in range(len(cols)):
                    tab[i, j].set_facecolor("#f2f2f2")
        ax.axis("off")
        ax.set_title(title, fontsize=11.5, fontweight="bold", pad=10)
    fig2.suptitle(f"SECTION 4 + junction — N={NS[0]}..{NS[-1]}, geo-mean over "
                  f"{nrep} chains/N (alpha={ALPHA:g})",
                  fontsize=11.5, fontweight="bold")
    fig2.text(0.5, 0.015, f"{POSS_DEF}\n{SAFE_DEF}\n{SETUP_DEF}",
              ha="center", fontsize=8, style="italic", color="#444444")
    fig2.tight_layout(rect=(0, 0.065, 1, 0.92))
    out2 = OUT / "sec4j_singlechain_table.png"
    fig2.savefig(out2, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out2}")


if __name__ == "__main__":
    main()
