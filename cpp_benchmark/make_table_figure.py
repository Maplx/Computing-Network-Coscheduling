"""Render the matrix-vs-graph benchmark as a polished table figure (PNG).

Pulls timing from results_scaling.json and the same-best-DAG verdict from
results_struct.json. Output: outputs/benchmark_table.png

Run:  python cpp_benchmark/make_table_figure.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager  # noqa: F401 (ensures font cache loaded)

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parent
OUT = _REPO / "outputs"
OUT.mkdir(exist_ok=True)


def _fmt_time(ms: float) -> str:
    if ms < 1000:
        return f"{ms:.0f} ms"
    s = ms / 1000.0
    if s < 100:
        return f"{s:.1f} s"
    return f"{s:.0f} s\n({s/60:.1f} min)"


def load_rows():
    scaling = json.load(open(_HERE / "results_scaling.json"))
    struct = json.load(open(_HERE / "results_struct.json"))
    same = {r["nodes"]: r["identical"] for r in struct}
    rows = []
    for r in scaling:
        cpp = r["cpp"]["total_ms"]
        gph = r["py_graph"]["total_ms"]
        rows.append([
            str(r["tasks"]),
            str(r["nodes"]),
            f'{int(r["cpp"]["generated"]):,}',
            _fmt_time(cpp),
            _fmt_time(gph),
            f"{cpp / gph:.1f}×",
            "✓ YES" if same.get(r["nodes"], False) else "✗ NO",
        ])
    return rows


COLUMNS = ["Tasks", "Nodes", "Permutations\n(candidates)",
           "Matrix method\n(C++)", "Graph method\n(Python)",
           "Speedup", "Same best\nDAG?"]

# colour palette
HEADER_BG = "#1f3a5f"
HEADER_FG = "white"
ROW_BG = ["#ffffff", "#eef3f9"]
SPEEDUP_BG = "#ffe8cc"
SPEEDUP_FG = "#9c4400"
SAME_FG = "#1b7a3d"
EDGE = "#c8d2de"


def main():
    rows = load_rows()
    ncol = len(COLUMNS)

    fig, ax = plt.subplots(figsize=(13.8, 3.4))
    ax.axis("off")
    ax.set_title("Finding the optimal single-rate DAG: matrix vs. graph backend",
                 fontsize=15, fontweight="bold", pad=18, color="#1f3a5f")

    col_widths = [0.08, 0.09, 0.17, 0.18, 0.18, 0.15, 0.15]
    tbl = ax.table(cellText=rows, colLabels=COLUMNS, cellLoc="center",
                   loc="center", colWidths=col_widths, bbox=[0, 0, 1, 1])
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(12)

    n_rows = len(rows)
    for (r, c), cell in tbl.get_cells().items() if hasattr(tbl, "get_cells") else tbl.get_celld().items():
        cell.set_edgecolor(EDGE)
        cell.set_linewidth(1.0)
        if r == 0:                                  # header
            cell.set_facecolor(HEADER_BG)
            cell.set_text_props(color=HEADER_FG, fontweight="bold")
            cell.set_height(cell.get_height() * 1.55)
        else:
            data_r = r - 1
            cell.set_facecolor(ROW_BG[data_r % 2])
            cell.set_height(cell.get_height() * 1.35)
            if c == 5:                              # speedup column
                cell.set_facecolor(SPEEDUP_BG)
                cell.set_text_props(color=SPEEDUP_FG, fontweight="bold")
            elif c == 6:                            # same best dag?
                cell.set_text_props(color=SAME_FG, fontweight="bold")

    fig.text(0.5, -0.02,
             "Large-hyperperiod geometric ladder (periods 10, 20, 40, ...); "
             "ψ=0 candidate space, 4 cores.  Matrix method = original authors' C++ tool.",
             ha="center", fontsize=9.5, color="#555555")

    out = OUT / "benchmark_table.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
