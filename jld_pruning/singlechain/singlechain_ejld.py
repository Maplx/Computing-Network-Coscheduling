"""Single-chain experiment for the 07-28 EJLD framework (two-sided pruning).

One chain = the whole task path T0->...->T_{N-1}; each task draws its period at
random from the pool (same chains as the older singlechain figures via
sample_chains). L = 1.0 * sum(task periods) -- unchanged convention.

Per chain, five counts:
  RTAS'20        faithful arrangement count (reference, no latency filter)
  raw GJLD       prod_e |EJLD_e|  (order-preserving + timing-feasible)
  edge-pruned    prod_e |EJLD'_e| after Step-A edge pruning (impossible ejlds out)
  surviving      gjlds NOT provably impossible  (extended-compositional LOWER bound)
  certified      gjlds provably bound-satisfying IF schedulable (UPPER bound)
Invariant: certified <= surviving <= edge-pruned <= raw.

Counting is exact via the triple-histogram DP (edge_triple_histogram — verified
bucket-identical to explicit enumeration and to brute-force gjld classification),
so non-harmonic global-HP edges with 1e22 ejlds are no problem.
Aggregation: geo-mean over the same batch of chains, zero counts floored to 1.
-> figures/singlechain_ejld.png
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/

import math
import random
from functools import lru_cache
from pathlib import Path

import matplotlib.pyplot as plt

from ejld_core import (Chain, DataEdge, count_singlechain_hist,
                       edge_triple_histogram, prune_edge_hists)
from jld_pruning_core import rtas_arrangement_count
from jld_pruning_singlechain_jld import HARM, NONHARM, SEED, _lcm, sample_chains

NS = list(range(2, 13))
REPS = 100
ALPHA = 1.0
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


@lru_cache(maxsize=None)
def _hist(Tp, Tc, hp):
    return edge_triple_histogram(DataEdge(Tp, Tc, hp))


def counts_for(per):
    """(rtas, raw, edge_pruned, surviving, certified) for one chain."""
    hp = _lcm(sorted(set(per)))
    edges = list(zip(per, per[1:]))
    hists = {i: dict(_hist(Tp, Tc, hp)) for i, (Tp, Tc) in enumerate(edges)}
    raw = 1
    for h in hists.values():
        raw *= sum(h.values())
    ch = Chain(tuple(per), tuple(range(len(edges))), ALPHA * sum(per))
    pruned = prune_edge_hists(hists, [ch])
    total, surviving, certified = count_singlechain_hist(
        [pruned[i] for i in range(len(edges))], ch)
    rtas = float(rtas_arrangement_count(per, psi0=False))
    assert certified <= surviving <= total <= raw
    return rtas, float(raw), float(total), float(surviving), float(certified)


def _gmean_floor(xs):
    xs = [x if x > 0 else 1.0 for x in xs]
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def series(pool):
    rng = random.Random(SEED)
    out = {k: [] for k in ("rtas", "raw", "pruned", "surviving", "certified")}
    frac_cert = []
    for n in NS:
        acc = {k: [] for k in out}
        for per in sample_chains(pool, n, REPS, rng):
            r, raw, t, s, c = counts_for(per)
            acc["rtas"].append(r); acc["raw"].append(raw); acc["pruned"].append(t)
            acc["surviving"].append(s); acc["certified"].append(c)
        for k in out:
            out[k].append(_gmean_floor(acc[k]))
        frac_cert.append(sum(1 for c in acc["certified"] if c > 0) / len(acc["certified"]))
        print(f"  [{pool}] N={n} done", flush=True)
    return out, frac_cert


# (key, label, color, marker, linewidth, linestyle) — overlapping lines stay visible:
# raw is drawn WIDE underneath, pruned medium dashed, surviving thin on top.
STYLE = [("rtas", "RTAS'20", "black", "s", 2.4, "-"),
         ("raw", "raw GJLD (no DA pruning)", "#999999", "", 5.0, "-"),
         ("pruned", "after edge-prune", "#ff7f0e", "", 2.8, "--"),
         ("surviving", "surviving (not impossible)", "#2ca02c", "o", 1.4, "-"),
         ("certified", "certified (schedulable ⇒ bound met)", "#d62728", "D", 2.0, "-")]


def draw_table(ax, title, out, frac_cert):
    cols = ["N", "RTAS'20", "raw GJLD\n(no DA pruning)", "after\nedge-prune",
            "surviving\n(not impossible)", "certified", "chains w/\ncert>0"]
    body = []
    for i, n in enumerate(NS):
        cert = "0" if frac_cert[i] == 0 else f"{out['certified'][i]:.3e}"
        body.append([str(n), f"{out['rtas'][i]:.3e}", f"{out['raw'][i]:.3e}",
                     f"{out['pruned'][i]:.3e}", f"{out['surviving'][i]:.3e}",
                     cert, f"{frac_cert[i]:.0%}"])
    tab = ax.table(cellText=body, colLabels=cols, loc="center", cellLoc="center")
    tab.auto_set_font_size(False)
    tab.set_fontsize(9)
    tab.scale(1, 1.5)
    for j in range(len(cols)):
        tab[0, j].set_facecolor("#dbe9f6")
        tab[0, j].set_text_props(fontweight="bold")
        tab[0, j].set_height(tab[0, j].get_height() * 1.6)
    for r in range(1, len(body) + 1):
        if r % 2 == 0:
            for j in range(len(cols)):
                tab[r, j].set_facecolor("#f2f2f2")
    ax.axis("off")
    ax.set_title(title, fontsize=13, fontweight="bold", pad=14)


def main():
    results = {}
    for pool, title in [(HARM, f"HARMONIC pool {HARM}"),
                        (NONHARM, f"NON-HARMONIC pool {NONHARM}")]:
        out, frac_cert = series(pool)
        results[title] = (out, frac_cert)
        print(f"\n{title}")
        print("  N " + " ".join(f"{k:>12}" for k, *_ in STYLE) + "   frac(cert>0)")
        for i, n in enumerate(NS):
            cells = " ".join(f"{out[k][i]:>12.3e}" for k, *_ in STYLE)
            print(f"  {n:>2} {cells}   {frac_cert[i]:>6.0%}")

    # --- line figure -------------------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6), sharey=True)
    for ax, (title, (out, _fc)) in zip(axes, results.items()):
        for z, (k, label, color, mk, lw, ls) in enumerate(STYLE):
            ax.plot(NS, out[k], marker=mk, linestyle=ls, color=color, lw=lw,
                    ms=4, label=label, zorder=2 + z)
        ax.set_yscale("log")
        ax.set_xlabel("chain length  N  (# tasks)", fontsize=11)
        ax.set_title(title, fontsize=12, fontweight="bold")
        ax.set_xticks(NS)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=8.5, loc="upper left")
    axes[0].set_ylabel("# candidates  (log scale)", fontsize=12)
    fig.suptitle("07-28 EJLD framework: two-sided compositional pruning vs RTAS'20  "
                 f"(L = Σ task periods; geo-mean over {REPS} chains/N, zeros floored to 1)",
                 fontsize=12, fontweight="bold")
    out_png = OUT / "singlechain_ejld.png"
    fig.savefig(out_png, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out_png}")

    # --- table figure ------------------------------------------------------------
    fig2, axes2 = plt.subplots(2, 1, figsize=(11.5, 11.5))
    for ax, (title, (out, fc)) in zip(axes2, results.items()):
        draw_table(ax, title, out, fc)
    fig2.suptitle("07-28 EJLD framework: two-sided compositional pruning vs RTAS'20\n"
                  f"(L = Σ task periods, α=1; geo-mean over {REPS} chains/N; "
                  "certified=0 means no chain had any certifiable gjld)",
                  fontsize=12, fontweight="bold")
    fig2.tight_layout(rect=(0, 0, 1, 0.94))
    out_png2 = OUT / "singlechain_ejld_table.png"
    fig2.savefig(out_png2, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out_png2}")


if __name__ == "__main__":
    main()
