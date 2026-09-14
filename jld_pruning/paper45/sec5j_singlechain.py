"""Section 5 (+ per-job junction bounds) on EXACTLY the enhanced experiment's
setup -- same chains as singlechain/singlechain_enhanced_n5_10.py (same pools,
seed, N, REPS, size guard), alpha = 1, same figure/table format.

Section 5 is a PER-graph-JLD method (job correspondence composes the
per-consumer tables along each IBC; paper 5.5: it does not avoid enumerating
edge-JLD combinations), so there is no per-edge convolution shortcut:
  * chains with raw <= EXACT_CAP graph JLDs are enumerated EXACTLY (DFS with
    prefix sharing of the composed tables);
  * larger chains are estimated by uniform Monte-Carlo sampling of MC_SAMPLES
    graph JLDs (each edge JLD drawn uniformly => uniform over the product);
    the possible/safe fractions are scaled by raw.  Such chains are flagged,
    the table shows how many chains per row are exact, and estimated cells
    carry an "≈".  A sampled 0 safe means "< 1/MC_SAMPLES of the space".
Classification per graph JLD (S5j):
    Uhat_j = max_sink [ sum_q UB_q(k_{q+1}) - sum_junc span_lb(junction job) ]
    Bhat_j = max_sink [ sum_q LB_q(k_{q+1}) - sum_junc span_ub(junction job) ]
    latency-safe iff Uhat_j < L ; pruned iff Bhat_j >= L ; possible = not pruned.
-> figures/sec5j_singlechain.png (+ _table.png); JSON cache + --replot.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / "singlechain"))

import json
import random
from pathlib import Path

import matplotlib.pyplot as plt

from jld_pruning_core import rtas_arrangement_count
from jld_pruning_singlechain_jld import HARM, NONHARM, SEED, _lcm
from paper45_core import EPS, _edge_data
from singlechain_enhanced_n5_10 import (NS, REPS, SET_CAP, _gmean_floor,
                                        draw_chain)

ALPHA = 1.0
EXACT_CAP = 2_000_000
MC_SAMPLES = 20_000
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
RESULTS_JSON = OUT / "sec5j_singlechain_results.json"


def _compose_step(rows, Uprev, Bprev, jprev):
    """One Section-5 step with per-job junction bounds (S5j)."""
    U = [r[1] + Uprev[r[0]] - jprev[r[0]][0] for r in rows]
    B = [r[2] + Bprev[r[0]] - jprev[r[0]][1] for r in rows]
    return U, B


def exact_counts(edges, L):
    """(pruned, safe) over the full graph-JLD space by prefix-sharing DFS."""
    ne = len(edges)
    res = {"p": 0, "s": 0}

    def rec(q, U, B, jprev):
        last = q == ne - 1
        for _pred, rows, _tri, jrows, _js in edges[q]:
            if q == 0:
                nU = [r[1] for r in rows]
                nB = [r[2] for r in rows]
            else:
                nU, nB = _compose_step(rows, U, B, jprev)
            if last:
                if max(nB) >= L - EPS:
                    res["p"] += 1
                elif max(nU) < L - EPS:
                    res["s"] += 1
            else:
                rec(q + 1, nU, nB, jrows)
    rec(0, None, None, None)
    return res["p"], res["s"]


def mc_counts(edges, L, rng, samples=MC_SAMPLES):
    """(pruned, safe) fractions from uniform sampling of the product space."""
    ne = len(edges)
    p = s = 0
    for _ in range(samples):
        U = B = jprev = None
        for q in range(ne):
            _pred, rows, _tri, jrows, _js = edges[q][rng.randrange(len(edges[q]))]
            if q == 0:
                U = [r[1] for r in rows]
                B = [r[2] for r in rows]
            else:
                U, B = _compose_step(rows, U, B, jprev)
            jprev = jrows
        if max(B) >= L - EPS:
            p += 1
        elif max(U) < L - EPS:
            s += 1
    return p / samples, s / samples


def chain_record(per, rng, alpha=ALPHA):
    H = _lcm(sorted(set(per)))
    L = alpha * float(sum(per))
    edges = [_edge_data(per[q], per[q + 1], H, SET_CAP)
             for q in range(len(per) - 1)]
    raw = 1
    for e in edges:
        raw *= len(e)
    rtas = float(rtas_arrangement_count(per, psi0=False))
    if raw <= EXACT_CAP:
        pr, sf = exact_counts(edges, L)
        return dict(per=per, rtas=rtas, raw_gjld=float(raw),
                    surv_gjld=float(raw - pr), cert_gjld=float(sf), exact=True)
    fp, fs = mc_counts(edges, L, rng)
    return dict(per=per, rtas=rtas, raw_gjld=float(raw),
                surv_gjld=(1.0 - fp) * raw, cert_gjld=fs * raw, exact=False)


def compute_results():
    results = {}
    for pool, title in [(HARM, f"HARMONIC pool {HARM}"),
                        (NONHARM, f"NON-HARMONIC pool {NONHARM}")]:
        rng = random.Random(SEED)              # identical draws to enhanced
        mc_rng = random.Random(SEED + 1)
        rows = []
        for n in NS:
            recs = []
            for _ in range(REPS):
                per = draw_chain(pool, n, rng)
                if per is None:
                    continue
                recs.append(chain_record(per, mc_rng))
            rows.append({"n": n, "recs": recs})
            nex = sum(1 for r in recs if r["exact"])
            print(f"  [{title.split()[0]}] N={n}: {len(recs)} chains "
                  f"({nex} exact, {len(recs) - nex} sampled)", flush=True)
        results[title] = rows
    RESULTS_JSON.write_text(json.dumps(results, indent=1))
    print(f"results cached to {RESULTS_JSON}")
    return results


POSS_DEF = ("latency-possible gjld = not provably violating any chain bound "
            "under Section 5 + per-job junction (B̂ < L); superset of latency-safe")
SAFE_DEF = ("latency-safe gjld = schedulable ⇒ latency OK under Section 5 + "
            "per-job junction (Û < L); does NOT assert schedulability")
SETUP_DEF = (f"same chains as the enhanced experiment; chains with ≤ {EXACT_CAP:.0e} "
             f"gjlds enumerated exactly, larger ones estimated by {MC_SAMPLES:,} "
             "uniform samples (rows with estimates marked ≈; sampled 0 = below "
             "1/samples)")


def _agg(row):
    recs = row["recs"]
    a = {"n": row["n"], "reps": len(recs),
         "n_exact": sum(1 for r in recs if r["exact"])}
    for k in ("rtas", "raw_gjld", "surv_gjld", "cert_gjld"):
        a[k] = _gmean_floor([r[k] for r in recs]) if recs else 1.0
    a["frac_safe"] = (sum(1 for r in recs if r["cert_gjld"] > 0)
                      / max(len(recs), 1))
    a["frac_pruned"] = (sum(1 for r in recs if r["surv_gjld"] < r["raw_gjld"])
                        / max(len(recs), 1))
    a["ratio_poss"] = a["surv_gjld"] / a["raw_gjld"]
    a["ratio_safe"] = (a["cert_gjld"] / a["raw_gjld"]) if a["frac_safe"] else 0.0
    a["est"] = a["n_exact"] < a["reps"]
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
        print(f"\n{title}  (Section 5 + per-job junction; geo-mean over {nrep} "
              "chains/N)")
        print(f"  {'N':>3} {'exact':>6} {'raw gjld':>10} {'poss gjld':>10} "
              f"{'safe gjld':>10} {'poss/raw':>8} {'safe/raw':>9} "
              f"{'ch.pruned':>9} {'ch.safe':>8}")
        for r in rows:
            print(f"  {r['n']:>3} {r['n_exact']:>2}/{r['reps']:<3} "
                  f"{r['raw_gjld']:>10.3e} {r['surv_gjld']:>10.3e} "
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
        ax.set_xlabel("chain length N   (bottom row: chains enumerated exactly)",
                      fontsize=10.5)
        ax.set_xticks(xs)
        ax.set_xticklabels([f"{r['n']}\n{r['n_exact']}/{r['reps']}" for r in rows],
                           fontsize=9)
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=9, loc="upper left")
    axes[0].set_ylabel("# candidates (log; zeros drawn at 1)", fontsize=11)
    fig.suptitle(f"SECTION 5 + per-job junction: N={NS[0]}..{NS[-1]}, geo-mean "
                 f"over {nrep} chains/N (alpha={ALPHA:g}, L = alpha · sum of periods)",
                 fontsize=12, fontweight="bold")
    fig.text(0.5, -0.1, f"{POSS_DEF}\n{SAFE_DEF}\n{SETUP_DEF}",
             ha="center", fontsize=8.5, style="italic", color="#444444")
    out = OUT / "sec5j_singlechain.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")

    # ---- table (enhanced style + exact column) ------------------------------------
    fig2, axes2 = plt.subplots(2, 1, figsize=(11.5, 6.8))
    for ax, (title, rows) in zip(axes2, results.items()):
        cols = ["N", "raw gjld set", "latency-possible\ngjld",
                "latency-safe\ngjld", "possible\n/ raw", "safe\n/ raw",
                "exact\nchains"]
        body = []
        for r in rows:
            e = "≈" if r["est"] else ""
            body.append([str(r["n"]), f"{r['raw_gjld']:.3e}",
                         f"{e}{r['surv_gjld']:.3e}",
                         ("0" if r["frac_safe"] == 0 else f"{e}{r['cert_gjld']:.3e}"),
                         f"{e}{r['ratio_poss']:.1%}",
                         f"{e}{r['ratio_safe'] * 100:.2g}%",
                         f"{r['n_exact']}/{r['reps']}"])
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
    fig2.suptitle(f"SECTION 5 + per-job junction — N={NS[0]}..{NS[-1]}, geo-mean "
                  f"over {nrep} chains/N (alpha={ALPHA:g})",
                  fontsize=11.5, fontweight="bold")
    fig2.text(0.5, 0.015, f"{POSS_DEF}\n{SAFE_DEF}\n{SETUP_DEF}",
              ha="center", fontsize=8, style="italic", color="#444444")
    fig2.tight_layout(rect=(0, 0.07, 1, 0.92))
    out2 = OUT / "sec5j_singlechain_table.png"
    fig2.savefig(out2, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out2}")


if __name__ == "__main__":
    main()
