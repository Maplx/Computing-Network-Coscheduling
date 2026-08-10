"""HARMONIC pool sensitivity: add 80 to the pool -> HP doubles for every chain
containing it (job counts per edge double), while harmonic alignment is preserved.

Question: is the harmonic advantage in singlechain_enhanced_n5_10 the ALIGNMENT
(same relative phase for every job => the max-over-jobs UB stays at its typical
value) or just the SMALL HP (few jobs => small JLD spaces vs HP-independent RTAS)?

Same enhanced ladder, caps, seed, REPS and output format as the main experiment;
panels = HARM [5,10,20,40] vs HARM+80 [5,10,20,40,80].  Size-guard rejections and
the accepted chains' 80-content are reported (the caps bias draws away from
80-heavy chains, e.g. a 5->5 edge at hp=80 blows the set cap -- disclosed).
-> figures/singlechain_enhanced_harm80.png (+ _table.png)
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/

import random
from pathlib import Path

import matplotlib.pyplot as plt

from ejld_core import DataEdge, count_ejlds
from jld_pruning_singlechain_jld import HARM, SEED, _lcm
from singlechain_enhanced_n5_10 import (NS, PAIR_CAP, REPS, SET_CAP, _gmean_floor,
                                        analyse)

HARM80 = HARM + [80]
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def draw_chain_stats(pool, n, rng, tries=200):
    """Same guard as the main experiment, but counts rejected draws."""
    rejects = 0
    for _ in range(tries):
        per = [rng.choice(pool) for _ in range(n)]
        hp = _lcm(sorted(set(per)))
        sz = [count_ejlds(DataEdge(Tp, Tc, hp)) for Tp, Tc in zip(per, per[1:])]
        if (any(s > SET_CAP for s in sz)
                or not all(a * b <= PAIR_CAP for a, b in zip(sz[0::2], sz[1::2]))):
            rejects += 1
            continue
        return per, rejects
    return None, rejects


def main():
    keys = ("rtas", "raw_ejld", "raw_gjld", "surv_ejld", "surv_gjld", "cert_gjld")
    results = {}
    for pool, title in [(HARM, f"HARMONIC pool {HARM}"),
                        (HARM80, f"HARMONIC pool {HARM80} (size-guarded draws)")]:
        rng = random.Random(SEED)
        rows = []
        for n in NS:
            acc = {k: [] for k in keys}
            done = rej = with80 = 0
            for _ in range(REPS):
                per, r = draw_chain_stats(pool, n, rng)
                rej += r
                if per is None:
                    continue
                if 80 in per:
                    with80 += 1
                vals = analyse(per)
                for k, v in zip(keys, vals):
                    acc[k].append(v)
                done += 1
            row = {k: _gmean_floor(acc[k]) for k in keys}
            row.update(n=n, reps=done, rej=rej, with80=with80,
                       frac_cert=sum(1 for c in acc["cert_gjld"] if c > 0)
                       / max(done, 1))
            rows.append(row)
            exp80 = 1.0 - (1.0 - 1.0 / len(pool)) ** n if 80 in pool else 0.0
            print(f"  [{title.split()[1]}] N={n}: {done} chains, {rej} draws "
                  f"rejected, w/80 {with80}/{done} (unbiased ~{exp80:.0%})",
                  flush=True)
        results[title] = rows
        print(f"\n{title}  (geo-mean over {REPS} chains/N, zeros floored to 1)")
        print(f"  {'N':>3} {'raw ejld':>10} {'raw gjld':>10} {'surv ejld':>10} "
              f"{'surv gjld':>10} {'cert gjld':>10} {'cert>0':>7} {'w/80':>5} "
              f"{'rejected':>8}")
        for r in rows:
            print(f"  {r['n']:>3} {r['raw_ejld']:>10.3g} {r['raw_gjld']:>10.3e} "
                  f"{r['surv_ejld']:>10.3g} {r['surv_gjld']:>10.3e} "
                  f"{r['cert_gjld']:>10.3e} {r['frac_cert']:>7.0%} "
                  f"{r['with80']:>5} {r['rej']:>8}")

    # ---- figure: RTAS / surv gjld / cert gjld only -------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.2), sharey=True)
    for ax, (title, rows) in zip(axes, results.items()):
        xs = [r["n"] for r in rows]
        ax.plot(xs, [r["rtas"] for r in rows], "s-", color="black", lw=2.4, ms=5,
                label="RTAS'20 job-DAG count")
        ax.plot(xs, [r["surv_gjld"] for r in rows], "o-", color="#2ca02c", lw=2.2,
                ms=5, label="surviving gjld")
        ax.plot(xs, [max(r["cert_gjld"], 1.0) for r in rows], "D-", color="#d62728",
                lw=2.2, ms=5, label="certified gjld")
        ax.set_yscale("log")
        ax.set_xlabel("chain length N", fontsize=11)
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.set_xticks(xs)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=9, loc="upper left")
    axes[0].set_ylabel("# candidates (log; zeros drawn at 1)", fontsize=11)
    fig.suptitle(f"Adding 80 to the harmonic pool: N=5..10, geo-mean over {REPS} "
                 "chains/N (alpha=1, L = sum of periods)",
                 fontsize=12, fontweight="bold")
    out = OUT / "singlechain_enhanced_harm80.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")

    # ---- table figure ------------------------------------------------------------
    fig2, axes2 = plt.subplots(2, 1, figsize=(11.5, 6.8))
    for ax, (title, rows) in zip(axes2, results.items()):
        cols = ["N", "raw ejld set", "raw gjld set", "survived\nejld set",
                "survived gjld", "certified gjld", "chains w/\ncert>0",
                "chains\nw/ 80"]
        body = [[str(r["n"]), f"{r['raw_ejld']:.3g}", f"{r['raw_gjld']:.3e}",
                 f"{r['surv_ejld']:.3g}", f"{r['surv_gjld']:.3e}",
                 ("0" if r["frac_cert"] == 0 else f"{r['cert_gjld']:.3e}"),
                 f"{r['frac_cert']:.0%}",
                 f"{r['with80']}/{r['reps']}"] for r in rows]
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
    fig2.suptitle(f"Adding 80 to the harmonic pool — N=5..10, geo-mean over {REPS} "
                  "chains/N (alpha=1)", fontsize=11.5, fontweight="bold")
    fig2.tight_layout(rect=(0, 0, 1, 0.92))
    out2 = OUT / "singlechain_enhanced_harm80_table.png"
    fig2.savefig(out2, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out2}")


if __name__ == "__main__":
    main()
