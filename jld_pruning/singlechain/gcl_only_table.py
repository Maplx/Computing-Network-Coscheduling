"""Minimal table: #tasks N (3..8) vs fraction of raw gjlds pruned by the best-case
fixed-GCL test alone.  ONE GCL setting (the user's original spec): TG=5, q3 window
[o,o+1), q4 [o+2,o+3), frame 1 ms, random port offsets.  Random task placement on
topo.txt end stations, random queue per edge, REPS chains/N x GCL_DRAWS draws.
-> figures/gcl_only_table.png
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))

import matplotlib.pyplot as plt

from gcl_enh_table import run_config, POOLS, REPS, GCL_DRAWS, OUT

TG, OPEN = 5, 1


def main():
    res = run_config(TG, OPEN, [1.0], "random", REPS)
    fig, axes = plt.subplots(1, 2, figsize=(9, 4.2))
    for ax, pname in zip(axes, POOLS):
        rows = res[pname][1.0]
        body = [[str(r["n"]), f"{r['gcl']:.1%}"] for r in rows]
        print(f"\n{pname}\n  N  pruned")
        for r in rows:
            print(f"  {r['n']}  {r['gcl']:.1%}")
        tab = ax.table(cellText=body, colLabels=["# tasks", "JLDs pruned\nby fixed GCL"],
                       loc="center", cellLoc="center", colWidths=[0.3, 0.5])
        tab.auto_set_font_size(False); tab.set_fontsize(10); tab.scale(1, 1.8)
        tab[0, 0].set_height(tab[0, 0].get_height() * 1.6)
        tab[0, 1].set_height(tab[0, 1].get_height() * 1.6)
        for j in range(2):
            tab[0, j].set_facecolor("#dbe9f6"); tab[0, j].set_text_props(fontweight="bold")
        for i in range(1, len(body) + 1):
            if i % 2 == 0:
                for j in range(2):
                    tab[i, j].set_facecolor("#f2f2f2")
        ax.axis("off"); ax.set_title(pname, fontsize=11, fontweight="bold", pad=6)
    fig.suptitle("Fraction of JLDs pruned by fixed GCL",
                 fontsize=11, fontweight="bold")
    fig.text(0.5, 0.02, f"GCL: TG={TG} ms, q3 window [o,o+1), q4 [o+2,o+3), frame 1 ms, "
             f"random port offsets; mean over {REPS} random chains/N × {GCL_DRAWS} offset draws",
             ha="center", fontsize=8.5, style="italic", color="#444444")
    fig.tight_layout(rect=(0, 0.06, 1, 0.92))
    out = OUT / "gcl_only_table.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
