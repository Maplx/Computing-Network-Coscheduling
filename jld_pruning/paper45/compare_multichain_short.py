"""MANY SHORT chains instead of one long chain: layered shared-task DAGs whose
source->sink paths are ALL 3-4 tasks long, evaluated under the four variants
(S4 / S4j / S5 / S5j).

A graph JLD must satisfy EVERY chain: latency-safe iff all chains certify
(for all c: U_c < alpha * sum(per_c)), pruned iff some chain proves violation
(exists c: B_c >= alpha * sum(per_c)).  Per-gjld thresholds are therefore
  safe threshold  gU = max_c U_c / sum(per_c)   (gjld safe for alpha > gU)
  prune threshold gB = max_c B_c / sum(per_c)   (gjld pruned for alpha <= gB)
so many chains make certification harder (AND) but pruning easier (OR) --
while short chains keep the junction slack small (1-2 junctions per chain),
which is exactly Section 5's favourable regime.

Configs (layer widths; edges = all pairs between consecutive layers; chains =
all paths, "有几条算几条"):
  fan3  [1,3,1] : 5 tasks,  6 edges,  3 chains of 3 tasks
  grid3 [2,2,2] : 6 tasks,  8 edges,  8 chains of 3 tasks
  fan4  [1,2,2,1]: 6 tasks, 8 edges,  4 chains of 4 tasks
  grid4 [2,2,2,2]: 8 tasks, 12 edges, 16 chains of 4 tasks
Periods drawn per task from the usual pools; H = lcm of ALL task periods;
draws redrawn until prod |edge JLD sets| <= GJLD_CAP (size-guarded, disclosed).
-> figures/compare_multichain_short.png (+ _table.png)
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / "singlechain"))

import math
import random
from itertools import product as iproduct
from pathlib import Path

import matplotlib.pyplot as plt

from jld_pruning_singlechain_jld import HARM, NONHARM, SEED, _lcm
from paper45_core import EPS, VARIANTS, W, _edge_data

CONFIGS = [("fan3", [1, 3, 1]), ("grid3", [2, 2, 2]),
           ("fan4", [1, 2, 2, 1]), ("grid4", [2, 2, 2, 2])]
REPS = 30
ALPHAS = (1.0, 1.25, 1.5)
SET_CAP = 2000
GJLD_CAP = 20_000
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def _gmean_floor(xs):
    xs = [x if x > 0 else 1.0 for x in xs]
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def build_dag(widths):
    """(tasks per layer, edges as (u, v) task-index pairs, chains as task-index
    tuples).  Tasks are numbered layer by layer."""
    layers, tid = [], 0
    for w in widths:
        layers.append(list(range(tid, tid + w)))
        tid += w
    edges = [(u, v) for a, b in zip(layers, layers[1:]) for u in a for v in b]
    chains = [tuple(path) for path in iproduct(*layers)]
    return tid, layers, edges, chains


def sweep_dag(widths, per, H):
    """Enumerate all graph JLDs of the DAG; per variant return class counts at
    each alpha in ALPHAS plus min/max per-gjld thresholds.  per: period of each
    task.  Returns None if the space exceeds GJLD_CAP."""
    ntasks, _layers, edges, chains = build_dag(widths)
    eidx = {e: i for i, e in enumerate(edges)}
    try:
        cand = [_edge_data(per[u], per[v], H, SET_CAP) for u, v in edges]
    except ValueError:
        return None
    raw = 1
    for c in cand:
        raw *= len(c)
    if raw == 0 or raw > GJLD_CAP:
        return None
    chain_edges = [[eidx[(c[i], c[i + 1])] for i in range(len(c) - 1)]
                   for c in chains]
    chain_sper = [float(sum(per[t] for t in c)) for c in chains]
    chain_periods = [[per[t] for t in c] for c in chains]

    res = dict(raw=raw, nchains=len(chains))
    for v in VARIANTS:
        for a in ALPHAS:
            res[f"p{v}@{a}"] = res[f"s{v}@{a}"] = 0
        res["as" + v] = float("inf")
        res["ap" + v] = float("-inf")

    for combo in iproduct(*cand):
        gU = {v: 0.0 for v in VARIANTS}
        gB = {v: float("-inf") for v in VARIANTS}
        for ce, sper, cper in zip(chain_edges, chain_sper, chain_periods):
            picks = [combo[i] for i in ce]
            juncW = 2 * W * (len(cper) - 2)
            juncT = 2 * sum(cper[1:-1])
            sumUB = sum(p[2][0] for p in picks)
            U4 = sumUB - juncW
            B4 = sum(p[2][2] for p in picks[:-1]) + picks[-1][2][1] - juncT
            U4j = sumUB - sum(p[4][0] for p in picks[:-1])
            B4j = (sum(p[2][2] for p in picks[:-1]) + picks[-1][2][1]
                   - sum(p[4][1] for p in picks[:-1]))
            Uq = [r[1] for r in picks[0][1]]
            Bq = [r[2] for r in picks[0][1]]
            Uqj, Bqj = list(Uq), list(Bq)
            for qi in range(1, len(picks)):
                rows = picks[qi][1]
                jprev = picks[qi - 1][3]
                Tj = cper[qi]
                Uq = [r[1] + Uq[r[0]] - 2 * W for r in rows]
                Bq = [r[2] + Bq[r[0]] - 2 * Tj for r in rows]
                Uqj = [r[1] + Uqj[r[0]] - jprev[r[0]][0] for r in rows]
                Bqj = [r[2] + Bqj[r[0]] - jprev[r[0]][1] for r in rows]
            U5, B5 = max(Uq), max(Bq)
            U5j, B5j = max(Uqj), max(Bqj)
            assert U5j <= min(U5, U4j) + EPS and min(U5, U4j) <= U4 + EPS
            assert B5j >= max(B5, B4j) - EPS and max(B5, B4j) >= B4 - EPS
            for v, UU, BB in (("4", U4, B4), ("4j", U4j, B4j),
                              ("5", U5, B5), ("5j", U5j, B5j)):
                gU[v] = max(gU[v], UU / sper)
                gB[v] = max(gB[v], BB / sper)
        for v in VARIANTS:
            res["as" + v] = min(res["as" + v], gU[v])
            res["ap" + v] = max(res["ap" + v], gB[v])
            for a in ALPHAS:
                if gB[v] >= a - EPS:
                    res[f"p{v}@{a}"] += 1
                elif gU[v] < a - EPS:
                    res[f"s{v}@{a}"] += 1
    return res


def draw_dag(widths, pool, rng, tries=300):
    ntasks = sum(widths)
    for _ in range(tries):
        per = [rng.choice(pool) for _ in range(ntasks)]
        H = _lcm(sorted(set(per)))
        r = sweep_dag(widths, per, H)
        if r is not None:
            return r
    return None


def main():
    results = {}
    for pool, title in [(HARM, f"HARMONIC pool {HARM}"),
                        (NONHARM, f"NON-HARMONIC pool {NONHARM}")]:
        rng = random.Random(SEED)
        rows = []
        for name, widths in CONFIGS:
            acc = {}
            done = 0
            for _ in range(REPS):
                r = draw_dag(widths, pool, rng)
                if r is None:
                    continue
                for k, val in r.items():
                    acc.setdefault(k, []).append(val)
                done += 1
            row = dict(name=name, widths=widths, reps=done,
                       nchains=acc["nchains"][0] if done else 0,
                       raw=_gmean_floor(acc["raw"]) if done else 0)
            for v in VARIANTS:
                for a in ALPHAS:
                    xs = acc.get(f"s{v}@{a}", [])
                    row[f"s{v}@{a}"] = _gmean_floor(xs) if xs else 0
                    row[f"fs{v}@{a}"] = (sum(1 for x in xs if x > 0)
                                         / max(done, 1))
                    xp = acc.get(f"p{v}@{a}", [])
                    row[f"p{v}@{a}"] = _gmean_floor(xp) if xp else 0
                    row[f"fp{v}@{a}"] = (sum(1 for x in xp if x > 0)
                                         / max(done, 1))
                row["as" + v] = (sum(acc["as" + v]) / done) if done else 0
                row["ap" + v] = (sum(acc["ap" + v]) / done) if done else 0
            rows.append(row)
            print(f"  [{title.split()[0]}] {name}: {done} DAGs", flush=True)
        results[title] = rows
        print(f"\n{title}  ({REPS} DAGs/config, L_c = alpha * sum(per of chain))")
        print(f"  {'config':>6} {'#ch':>4} {'raw':>8} | "
              f"{'safe@1.25 4/4j/5/5j':>22} | {'pruned@1 4/4j/5/5j':>21} | "
              f"{'a*safe 4 4j 5j':>16} | {'a*pr 4 5j':>11}")
        for r in rows:
            s = "/".join(f"{r[f's{v}@1.25']:.3g}" if r[f"fs{v}@1.25"] > 0
                         else "0" for v in VARIANTS)
            p = "/".join(f"{r[f'p{v}@1.0']:.3g}" if r[f"fp{v}@1.0"] > 0
                         else "0" for v in VARIANTS)
            print(f"  {r['name']:>6} {r['nchains']:>4} {r['raw']:>8.3g} | "
                  f"{s:>22} | {p:>21} | "
                  f"{r['as4']:>5.2f} {r['as4j']:>5.2f} {r['as5j']:>5.2f} | "
                  f"{r['ap4']:>5.2f} {r['ap5j']:>5.2f}")

    # ---- figure (enhanced style; x = config) -------------------------------------
    LSTY = [("s4@1.25", "latency-safe: Sec.4 (generic)", "#f4a3a3", "--", 1.8, "o"),
            ("s4j@1.25", "latency-safe: Sec.4 + junction", "#e05c5c", "-.", 2.0, "o"),
            ("s5@1.25", "latency-safe: Sec.5 (generic)", "#d62728", ":", 2.0, "D"),
            ("s5j@1.25", "latency-safe: Sec.5 + per-job junction",
             "#8c0e0e", "-", 2.6, "D")]
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.4), sharey=True)
    for ax, (title, rows) in zip(axes, results.items()):
        xs = range(len(rows))
        labels = [f"{r['name']}\n{r['nchains']} chains" for r in rows]
        ax.plot(xs, [r["raw"] for r in rows], "s-", color="black", lw=2.4,
                ms=5, label="raw gjld set")
        for key, label, color, ls, lw, mk in LSTY:
            ax.plot(xs, [max(r[key], 1.0) for r in rows], marker=mk,
                    linestyle=ls, color=color, lw=lw, ms=4, label=label)
        ax.set_yscale("log")
        ax.set_xticks(list(xs))
        ax.set_xticklabels(labels, fontsize=9)
        ax.set_xlabel("DAG config (all chains 3-4 tasks)", fontsize=11)
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=8.5, loc="upper left")
    axes[0].set_ylabel("# gjld candidates (log; zeros drawn at 1)", fontsize=11)
    fig.suptitle("Many SHORT chains (shared-task DAGs): latency-safe gjlds at "
                 f"α = 1.25 (geo-mean over {REPS} DAGs/config)",
                 fontsize=12, fontweight="bold")
    fig.text(0.5, -0.04,
             "A gjld is latency-safe iff EVERY chain certifies (U_c < α·Σper_c "
             "for all chains) and pruned iff ANY chain proves violation.  Short "
             "chains have 1-2 junctions, so the junction slack that kills the "
             "long-chain tests stays small; many chains make certification an "
             "AND (harder) and pruning an OR (easier).",
             ha="center", fontsize=8, style="italic", color="#444444")
    out = OUT / "compare_multichain_short.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")

    # ---- table -------------------------------------------------------------------
    fig2, axes2 = plt.subplots(2, 1, figsize=(13, 6.6))
    for ax, (title, rows) in zip(axes2, results.items()):
        cols = ["config", "chains ×\nlength", "raw gjld", "pruned @α=1\nS4 → S5j",
                "safe @α=1.25\nS4 → S4j → S5 → S5j", "safe @α=1.5\nS4 → S5j",
                "first-safe α*\nS4 → S4j → S5j", "first-prune α*\nS4 → S5j"]
        body = []
        for r in rows:
            clen = len(r["widths"])
            def f(v, a):
                return (f"{r[f's{v}@{a}']:.3g}" if r[f"fs{v}@{a}"] > 0 else "0")
            def fp(v, a):
                return (f"{r[f'p{v}@{a}']:.3g}" if r[f"fp{v}@{a}"] > 0 else "0")
            body.append([r["name"], f"{r['nchains']} × {clen}",
                         f"{r['raw']:.3g}",
                         f"{fp('4', 1.0)} → {fp('5j', 1.0)}",
                         f"{f('4', 1.25)} → {f('4j', 1.25)} → "
                         f"{f('5', 1.25)} → {f('5j', 1.25)}",
                         f"{f('4', 1.5)} → {f('5j', 1.5)}",
                         f"{r['as4']:.2f} → {r['as4j']:.2f} → {r['as5j']:.2f}",
                         f"{r['ap4']:.2f} → {r['ap5j']:.2f}"])
        tab = ax.table(cellText=body, colLabels=cols, loc="center",
                       cellLoc="center")
        tab.auto_set_font_size(False)
        tab.set_fontsize(8.5)
        tab.scale(1, 1.6)
        tab.auto_set_column_width(list(range(len(cols))))
        for j in range(len(cols)):
            tab[0, j].set_facecolor("#dbe9f6")
            tab[0, j].set_text_props(fontweight="bold")
            tab[0, j].set_height(tab[0, j].get_height() * 1.7)
        for i in range(1, len(body) + 1):
            if i % 2 == 0:
                for j in range(len(cols)):
                    tab[i, j].set_facecolor("#f2f2f2")
        ax.axis("off")
        ax.set_title(title, fontsize=11.5, fontweight="bold", pad=10)
    fig2.suptitle("Many SHORT chains — classification per graph JLD (must "
                  f"satisfy ALL chains; geo-mean over {REPS} DAGs/config)",
                  fontsize=11.5, fontweight="bold")
    fig2.text(0.5, 0.015, "first-safe α* = min over gjlds of max_c U_c/Σper_c; "
              "first-prune α* = max over gjlds of max_c B_c/Σper_c.  "
              "Size-guarded draws (raw ≤ 2e4).",
              ha="center", fontsize=8, style="italic", color="#444444")
    fig2.tight_layout(rect=(0, 0.05, 1, 0.93))
    out2 = OUT / "compare_multichain_short_table.png"
    fig2.savefig(out2, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out2}")


if __name__ == "__main__":
    main()
