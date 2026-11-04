"""Slide 3 figure (timeline style): running example A=5, B=10, C=20, WCET 1, L=18.
Top: fresher precedence never breaks latency safety.  Bottom: staler precedence never
breaks schedulability."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from pathlib import Path

OUT = Path(__file__).resolve().parent
H = 20


def row(ax, y, T, name, boxes=None, w=1.0, label_w=None):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.5)
    n = H // T
    for k in range(n + 1):
        ax.annotate("", xy=(k * T, y + 1.5), xytext=(k * T, y), arrowprops=dict(arrowstyle="->", lw=1.2))
    pos = {}
    for k in range(n):
        x0 = boxes[k] if boxes else k * T + 0.25
        bw = w if boxes else (label_w or 1.6)
        ax.add_patch(Rectangle((x0, y + 0.22), bw, 0.95, fc="white", ec="black", lw=1.3, zorder=3))
        ax.text(x0 + bw / 2, y + 0.7, f"{name}{k}", ha="center", va="center", fontsize=10, zorder=4)
        pos[k] = (x0, x0 + bw)
    return pos


fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 7.6))

# ---------------- top: latency safety --------------------------------------------
ax = ax1
pa = row(ax, 8, 5, "A", label_w=1.3)
pb = row(ax, 4, 10, "B", label_w=1.6)
pc = row(ax, 0, 20, "C", label_w=1.6)
# C0 after B0 (both cases), B0 after A0 (stale, dashed) or after A1 (fresher, solid)
ax.annotate("", xy=(pc[0][0] + 0.8, 1.2), xytext=(pb[0][0] + 0.8, 4.22), arrowprops=dict(arrowstyle="->", lw=1.5))
ax.text(1.4, 2.4, "C0 after B0", fontsize=9.5)
ax.annotate("", xy=(pb[0][0] + 0.5, 5.2), xytext=(pa[0][0] + 0.6, 8.22), arrowprops=dict(arrowstyle="->", lw=1.4, ls="--", color="gray"))
ax.text(-0.4, 6.3, "stale:\nB0 after A0", fontsize=9.5, color="gray", ha="left")
ax.annotate("", xy=(pb[0][0] + 1.2, 5.2), xytext=(pa[1][0] + 0.6, 8.22), arrowprops=dict(arrowstyle="->", lw=1.6))
ax.text(4.9, 6.6, "fresher: B0 after A1", fontsize=9.5)
ax.annotate("", xy=(pb[1][0] + 0.8, 5.2), xytext=(pa[1][0] + 1.0, 8.22), arrowprops=dict(arrowstyle="->", lw=1.4))
ax.text(8.4, 6.6, "B1 after A1 (same in both JLD$_G$s)", fontsize=9.5)
# worst-case DA arrows: release(source) .. deadline(C0) = 20
ax.annotate("", xy=(20, -0.9), xytext=(0, -0.9), arrowprops=dict(arrowstyle="<->", lw=1.6, color="gray"))
ax.text(10, -1.3, "source A0: worst-case DA = d(C0) − r(A0) = 20 − 0 = 20 ≥ L = 18   not safe", ha="center", va="top", fontsize=10, color="gray")
ax.annotate("", xy=(20, -2.6), xytext=(5, -2.6), arrowprops=dict(arrowstyle="<->", lw=1.6, color="#2e7d32"))
ax.text(12.5, -3.0, "source A1: worst-case DA = 20 − 5 = 15 < 18   safe", ha="center", va="top", fontsize=10, color="#2e7d32")
ax.set_xlim(-0.6, 20.8)
ax.set_ylim(-4.3, 10)
ax.axis("off")
ax.set_title("Fresher precedence never increases the worst-case DA: worst-case DA = deadline(sink) − release(source);\n"
             "a fresher source is released later, so the worst-case DA only shrinks   (A = 5, B = 10, C = 20, L = 18)",
             fontsize=10.5, loc="left")

# ---------------- bottom: schedulability -----------------------------------------
ax = ax2
sa = [1, 6, 11, 16]     # scheduled starts (WCET 1)
sb = [8, 12]
sc = [13]
pa = row(ax, 8, 5, "A", boxes=sa)
pb = row(ax, 4, 10, "B", boxes=sb)
pc = row(ax, 0, 20, "C", boxes=sc)
ax.annotate("", xy=(sb[0] + 0.5, 5.2), xytext=(sa[1] + 1.0, 8.22), arrowprops=dict(arrowstyle="->", lw=1.6))
ax.text(8.6, 7.2, "fresher: B0 starts ≥ f(A1) = 7  ✓ (starts at 8)", fontsize=9.5)
ax.annotate("", xy=(sb[0] + 0.2, 5.2), xytext=(sa[0] + 1.0, 8.22), arrowprops=dict(arrowstyle="->", lw=1.4, ls="--", color="gray"))
ax.text(0.2, 5.6, "staler: B0 starts ≥ f(A0) = 2  ✓ (same schedule)", fontsize=9.5, color="gray")
ax.annotate("", xy=(sc[0] + 0.5, 1.2), xytext=(sb[0] + 1.0, 4.22), arrowprops=dict(arrowstyle="->", lw=1.5))
ax.text(12.6, 3.0, "C0 starts ≥ f(B0) = 9  ✓ (starts at 13)", fontsize=9.5)
ax.annotate("", xy=(sb[1] + 0.5, 5.2), xytext=(sa[1] + 1.0, 8.22), arrowprops=dict(arrowstyle="->", lw=1.4))
ax.text(12.9, 6.2, "B1 starts ≥ f(A1) = 7  ✓ (starts at 12)", fontsize=9.5)
ax.set_xlim(-0.6, 20.8)
ax.set_ylim(-0.8, 10)
ax.axis("off")
ax.set_title("Staler precedence never breaks schedulability: a schedule for the fresher JLD$_G$ starts B0 after A1,\n"
             "hence after A0; deadlines, CU non-overlap and GCL slots do not depend on the precedence",
             fontsize=10.5, loc="left")

fig.tight_layout()
fig.savefig(OUT / "slide3_example.png", dpi=180)
print("written")
