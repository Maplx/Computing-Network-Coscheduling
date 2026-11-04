"""The two monotonicities on the extended graph.  A (ECU1, T=5, C=1) -> N (gated hop SW->ECU2, q3,
gate every 5 ms at offset 4, frame 1 ms) -> B (ECU2, T=10, C=1) -> C (ECU2, T=20, C=1), B->C local.
Top: fresher precedence never increases the worst-case DA (B1 after N_1 vs B1 after N_2).
Bottom: staler precedence never breaks schedulability (a schedule for the fresher JLD also realizes the staler one)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from pathlib import Path

OUT = Path(__file__).resolve().parent
H = 20
GRY, GRN, RED = "#888888", "#2e7d32", "#c0392b"
GATES = [4, 9, 14, 19]


def row(ax, y, T, name, boxes, C=1.0, box_w=None):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.4)
    for k in range(H // T + 1):
        ax.annotate("", xy=(k * T, y + 1.35), xytext=(k * T, y), arrowprops=dict(arrowstyle="->", lw=1.1))
    pos = {}
    for k, x0 in boxes.items():
        w = box_w if box_w else C
        ax.add_patch(Rectangle((x0, y + 0.2), w, 0.85, fc="white", ec="black", lw=1.2, zorder=3))
        ax.text(x0 + w / 2, y + 0.62, f"{name}{k}", ha="center", va="center", fontsize=9, zorder=4)
        pos[k] = (x0, x0 + w)
    return pos


def gates(ax, y, frames):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.4)
    for g in GATES:
        ax.add_patch(Rectangle((g, y + 0.12), 1, 1.0, fc="#dfe9f5", ec="#5b7fa6", lw=1.0, zorder=2))
    pos = {}
    for k, g in frames.items():
        ax.add_patch(Rectangle((g, y + 0.2), 1, 0.85, fc="white", ec="black", lw=1.2, zorder=3))
        ax.text(g + 0.5, y + 0.62, f"N{k}", ha="center", va="center", fontsize=8.3, zorder=4)
        pos[k] = (g, g + 1)
    return pos


def arrow(ax, x0, y0, x1, y1, col="black", ls="-", lw=1.4):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="->", lw=lw, color=col, ls=ls))


def labels(ax, yA, yN, yB, yC):
    ax.text(-0.5, yA + 0.62, "A  (ECU1)\nT=5, C=1", ha="right", va="center", fontsize=8.5)
    ax.text(-0.5, yN + 0.62, "N: SW→ECU2, q3\ngate every 5 ms\narrival = gate end", ha="right", va="center", fontsize=8.5)
    ax.text(-0.5, yB + 0.62, "B  (ECU2)\nT=10, C=1", ha="right", va="center", fontsize=8.5)
    ax.text(-0.5, yC + 0.62, "C  (ECU2)\nT=20, C=1", ha="right", va="center", fontsize=8.5)


fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11.5, 9.6))

# ---------------- top: worst-case DA ---------------------------------------------------
ax = ax1
yA, yN, yB, yC = 10.5, 7.6, 4.7, 1.8
pa = row(ax, yA, 5, "A", {k: 5 * k + 0.25 for k in range(4)}, box_w=1.3)
pn = gates(ax, yN, {k: GATES[k] for k in range(4)})
pb = row(ax, yB, 10, "B", {0: 0.25, 1: 10.25}, box_w=1.6)
pc = row(ax, yC, 20, "C", {0: 0.25}, box_w=1.6)
labels(ax, yA, yN, yB, yC)
# fixed stream dependencies A_k -> N_k (thin)
for k in range(4):
    arrow(ax, pa[k][1], yA + 0.2, pn[k][0] + 0.5, yN + 1.12, col="#5b7fa6", lw=0.9)
ax.text(0.0, yN + 1.55, "$A_k \\to N_k$ fixed", fontsize=8.2, color="#5b7fa6")
# B0 after N0 (same in both), B1 after N1 (stale, dashed) or after N2 (fresher, solid)
arrow(ax, pn[0][1], yN + 0.2, pb[0][0] + 0.6, yB + 1.05)
ax.text(2.7, yB + 1.2, "B0 after N0 (same in both)", fontsize=8.5)
arrow(ax, pn[1][1], yN + 0.2, pb[1][0] + 0.3, yB + 1.05, col=GRY, ls="--")
ax.text(6.0, yB + 1.9, "stale: B1 after N1", fontsize=8.5, color=GRY)
arrow(ax, pn[2][1], yN + 0.2, pb[1][0] + 1.2, yB + 1.05)
ax.text(13.3, yB + 1.2, "fresher: B1 after N2", fontsize=8.5)
arrow(ax, pb[1][0] + 0.8, yB + 0.2, pc[0][0] + 1.2, yC + 1.05)
ax.text(4.0, yC + 1.2, "C0 after B1 (same in both)", fontsize=8.5)
# worst-case DA spans: r(source) .. d(C0) = 20
ax.annotate("", xy=(20, yC - 0.85), xytext=(5, yC - 0.85), arrowprops=dict(arrowstyle="<->", lw=1.6, color=GRY))
ax.text(12.5, yC - 1.2, "source A1 (via N1): worst-case DA = d(C0) − r(A1) = 20 − 5 = 15", ha="center", va="top", fontsize=9, color=GRY)
ax.annotate("", xy=(20, yC - 2.35), xytext=(10, yC - 2.35), arrowprops=dict(arrowstyle="<->", lw=1.6, color=GRN))
ax.text(15, yC - 2.7, "source A2 (via N2): worst-case DA = 20 − 10 = 10", ha="center", va="top", fontsize=9, color=GRN)
ax.set_xlim(-0.6, 20.8)
ax.set_ylim(yC - 3.9, yA + 2.0)
ax.axis("off")
ax.set_title("Fresher precedence never increases the worst-case DA: worst-case DA = deadline(sink) − release(source);\n"
             "a fresher frame carries a later-released source, so the worst-case DA only shrinks", fontsize=10.5, loc="left")

# ---------------- bottom: schedulability -----------------------------------------------
ax = ax2
sa = {0: 0.25, 1: 5.25, 2: 10.25, 3: 15.25}      # A_k at release, C=1
sb = {0: 6.0, 1: 15.0}                            # B0 after N0 (arr 5), B1 after N2 (arr 15)
sc = {0: 16.0}                                    # C0 after B1 (f=16)
pa = row(ax, yA, 5, "A", sa, box_w=1.0)
pn = gates(ax, yN, {k: GATES[k] for k in range(4)})
pb = row(ax, yB, 10, "B", sb, box_w=1.0)
pc = row(ax, yC, 20, "C", sc, box_w=1.0)
labels(ax, yA, yN, yB, yC)
for k in range(4):
    arrow(ax, pa[k][1], yA + 0.2, pn[k][0] + 0.5, yN + 1.12, col="#5b7fa6", lw=0.9)
ax.text(0.0, yN + 1.55, "$A_k \\to N_k$ fixed", fontsize=8.2, color="#5b7fa6")
arrow(ax, pn[0][1], yN + 0.2, sb[0] + 0.3, yB + 1.05)
ax.text(0.6, yB + 1.55, "B0 ≥ arr(N0) = 5  ✓ (starts 6)", fontsize=8.5)
arrow(ax, pn[2][1], yN + 0.2, sb[1] + 0.5, yB + 1.05)
ax.text(15.9, yB + 1.55, "fresher: B1 ≥ arr(N2) = 15  ✓\n(starts at 15)", fontsize=8.5)
arrow(ax, pn[1][1], yN + 0.2, sb[1] + 0.2, yB + 1.05, col=GRY, ls="--")
ax.text(8.4, yB + 1.25, "staler: B1 ≥ arr(N1) = 10  ✓", fontsize=8.5, color=GRY)
arrow(ax, sb[1] + 1.0, yB + 0.2, sc[0] + 0.5, yC + 1.05)
ax.text(5.5, yC + 1.55, "C0 ≥ f(B1) = 16  ✓ (starts 16, deadline 20)", fontsize=8.5)
ax.set_xlim(-0.6, 20.8)
ax.set_ylim(yC - 0.9, yA + 2.0)
ax.axis("off")
ax.set_title("Staler precedence never breaks schedulability: a schedule for the fresher JLD$_G$ starts B1 after frame N2 arrived,\n"
             "hence after N1; deadlines, CU non-overlap and the gates of the network jobs do not depend on the precedence",
             fontsize=10.5, loc="left")
fig.tight_layout()
fig.savefig(OUT / "monotone_net.png", dpi=180, bbox_inches="tight")
print("written")
