"""Main-idea slide figure: nested sets + the representative-subset property."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from pathlib import Path

OUT = Path(__file__).resolve().parent
fig, ax = plt.subplots(figsize=(13, 5.6))
ax.set_xlim(0, 13)
ax.set_ylim(0, 5.6)
ax.axis("off")


def rbox(x, y, w, h, fc, ec, lw=1.4, r=0.25):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0.02,rounding_size={r}", fc=fc, ec=ec, lw=lw, zorder=1))


# ---- nested sets ------------------------------------------------------------------------
rbox(0.4, 0.5, 6.4, 4.7, "#f4f4f4", "#555555")
ax.text(0.65, 4.95, "all JLD$_G$ of an application DAG\n(5 tasks: 10$^{9}$ – 10$^{25}$;   12 tasks: 10$^{42}$ – 10$^{52}$)", fontsize=11, va="top")
rbox(1.3, 0.9, 4.6, 3.3, "#dff0df", "#2e7d32")
ax.text(1.55, 3.95, "latency-safe JLD$_G$   (0.1 % – 50 % of all)", fontsize=11, va="top", color="#1b5e20")
ax.text(1.55, 3.45, "we do not know which of them, if any,\nhas a feasible schedule", fontsize=9.5, va="top", color="#1b5e20")
# R: a small yellow region inside the green set
rbox(1.9, 1.15, 3.4, 1.15, "#fff8e1", "#b8860b", lw=1.6, r=0.2)
ax.text(3.6, 1.72, "R: a small subset of the\nlatency-safe JLD$_G$", fontsize=10, ha="center", va="center", color="#7a5c00")
ax.annotate("", xy=(5.3, 2.0), xytext=(7.3, 3.45), arrowprops=dict(arrowstyle="->", lw=1.3, color="#b8860b", ls="--"))
# ---- right: the property ----------------------------------------------------------------
ax.text(7.3, 5.15, "What we want: a subset R of the latency-safe JLD$_G$ with", fontsize=11.5, va="top", weight="bold")
rbox(7.3, 3.35, 5.4, 1.45, "#fff8e1", "#b8860b")
ax.text(7.55, 4.62, "if ANY latency-safe JLD$_G$ has a feasible schedule,\nthen SOME member of R has one", fontsize=11.5, va="top")
ax.text(7.3, 3.05, "so it is enough to look for feasible schedules of the members of R:", fontsize=10.5, va="top")
ax.text(7.55, 2.6, "•  one of them has a feasible schedule  →  done\n"
                   "     (it is latency-safe, so the data age bound holds)\n"
                   "•  none of them has one  →  no latency-safe JLD$_G$ has a feasible schedule\n"
                   "     (no need to try the others)", fontsize=10.5, va="top")
fig.savefig(OUT / "mainidea.png", dpi=180, bbox_inches="tight")
print("written")
