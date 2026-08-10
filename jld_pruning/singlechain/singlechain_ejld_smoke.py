"""Smoke test of the (original) EJLD two-sided framework: N = 2..8, ONE chain per N.

Per chain (alpha = 1, L = sum of periods): RTAS'20, raw |GJLD|, after Step-A
edge-prune, surviving (not impossible), certified — exact counts via the verified
triple-histogram DP (no sampling, no averaging; the table shows each chain's actual
periods and hyperperiod).  -> figures/singlechain_ejld_smoke.png (+ _table.png)
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/

import random
from pathlib import Path

import matplotlib.pyplot as plt

from jld_pruning_singlechain_jld import HARM, NONHARM, SEED, _lcm, sample_chains
from singlechain_ejld import counts_for

NS = list(range(2, 9))
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)

KEYS = ("rtas", "raw", "pruned", "surviving", "certified")
STYLE = [("rtas", "RTAS'20", "black", "s", 2.4, "-"),
         ("raw", "raw GJLD (no DA pruning)", "#999999", "", 5.0, "-"),
         ("pruned", "after edge-prune", "#ff7f0e", "", 2.8, "--"),
         ("surviving", "surviving (not impossible)", "#2ca02c", "o", 1.4, "-"),
         ("certified", "certified", "#d62728", "D", 2.0, "-")]


def series(pool):
    rng = random.Random(SEED)
    rows = []
    for n in NS:
        per = sample_chains(pool, n, 1, rng)[0]        # exactly ONE chain per N
        r, raw, t, s, c = counts_for(per)
        rows.append(dict(n=n, per=tuple(per), hp=_lcm(sorted(set(per))),
                         rtas=r, raw=raw, pruned=t, surviving=s, certified=c))
    return rows


def draw_table(ax, title, rows):
    cols = ["N", "periods", "hp", "RTAS'20", "raw GJLD", "edge-pruned",
            "surviving", "certified"]
    body = [[str(r["n"]), str(r["per"]), str(r["hp"]), f"{r['rtas']:.2e}",
             f"{r['raw']:.2e}", f"{r['pruned']:.2e}", f"{r['surviving']:.2e}",
             ("0" if r["certified"] == 0 else f"{r['certified']:.2e}")]
            for r in rows]
    tab = ax.table(cellText=body, colLabels=cols, loc="center", cellLoc="center")
    tab.auto_set_font_size(False)
    tab.set_fontsize(9)
    tab.scale(1, 1.5)
    tab.auto_set_column_width(list(range(len(cols))))
    for j in range(len(cols)):
        tab[0, j].set_facecolor("#dbe9f6")
        tab[0, j].set_text_props(fontweight="bold")
    for i in range(1, len(body) + 1):
        if i % 2 == 0:
            for j in range(len(cols)):
                tab[i, j].set_facecolor("#f2f2f2")
    ax.axis("off")
    ax.set_title(title, fontsize=12, fontweight="bold", pad=12)


def main():
    results = {}
    for pool, title in [(HARM, f"HARMONIC pool {HARM}"),
                        (NONHARM, f"NON-HARMONIC pool {NONHARM}")]:
        rows = series(pool)
        results[title] = rows
        print(f"\n{title}   (one chain per N, alpha=1, L = sum of periods)")
        print(f"  {'N':>2} {'periods':<22} {'hp':>4} {'RTAS':>10} {'raw':>10} "
              f"{'pruned':>10} {'surviving':>10} {'certified':>9}")
        for r in rows:
            print(f"  {r['n']:>2} {str(r['per']):<22} {r['hp']:>4} {r['rtas']:>10.2e} "
                  f"{r['raw']:>10.2e} {r['pruned']:>10.2e} {r['surviving']:>10.2e} "
                  f"{r['certified']:>9.0f}")

    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.2), sharey=True)
    for ax, (title, rows) in zip(axes, results.items()):
        for z, (k, label, color, mk, lw, ls) in enumerate(STYLE):
            ys = [max(r[k], 1.0) for r in rows]        # log axis: show 0 at floor 1
            ax.plot(NS, ys, marker=mk, linestyle=ls, color=color, lw=lw, ms=4,
                    label=label, zorder=2 + z)
        ax.set_yscale("log")
        ax.set_xlabel("chain length N  (# tasks; ONE random chain per N)", fontsize=10)
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.set_xticks(NS)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=8, loc="upper left")
    axes[0].set_ylabel("# candidates (log; zeros drawn at 1)", fontsize=11)
    fig.suptitle("EJLD framework smoke test: N=2..8, one chain per N (alpha=1)",
                 fontsize=12, fontweight="bold")
    out = OUT / "singlechain_ejld_smoke.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")

    fig2, axes2 = plt.subplots(2, 1, figsize=(11, 7.5))
    for ax, (title, rows) in zip(axes2, results.items()):
        draw_table(ax, title, rows)
    fig2.suptitle("EJLD framework smoke test — exact counts, one chain per N "
                  "(alpha=1, L = sum of periods)", fontsize=12, fontweight="bold")
    fig2.tight_layout(rect=(0, 0, 1, 0.93))
    out2 = OUT / "singlechain_ejld_smoke_table.png"
    fig2.savefig(out2, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out2}")


if __name__ == "__main__":
    main()
