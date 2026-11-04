"""All 12 JLD_G of the extended chain A -> N -> B -> C (A 5, B 10, C 20, WCET 1, L = 18), latency side only:
candidate lists from releases and deadlines (gates not applied yet), green = latency-safe, red = minimal safe.
Left: the chain with one JLD_G drawn."""
import itertools
from collections import defaultdict
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

OUT = Path(__file__).resolve().parent
TA, TB, TC, L = 5, 10, 20, 18
GATES = [4, 9, 14, 19]                      # gate every 5 ms, offset 4; frame 1 ms
arrival = [g + 1 for g in GATES]            # N_k arrives at 5, 10, 15, 20
winB = [[k for k in range(4) if arrival[k] <= (j + 1) * TB - 1] for j in range(2)]   # B_j must start by its deadline - 1
winC = [[0, 1]]


def seqs(wins):
    return [c for c in itertools.product(*wins) if all(c[i] <= c[i + 1] for i in range(len(c) - 1))]


nodes = [(b, c) for b in seqs(winB) for c in seqs(winC)]
theta = (TC - L) // TA + 1
safe = {g: g[0][g[1][0]] >= theta for g in nodes}
S = [g for g in nodes if safe[g]]
leq = lambda g, h: all(x <= y for x, y in zip(g[0] + g[1], h[0] + h[1]))
minimal = {g for g in S if not any(h != g and leq(h, g) for h in S)}
covers = [(g, h) for g in nodes for h in nodes if g != h and leq(g, h)
          and not any(k != g and k != h and leq(g, k) and leq(k, h) for k in nodes)]
rank = {g: sum(g[0]) + sum(g[1]) for g in nodes}
by_rank = defaultdict(list)
for g in nodes:
    by_rank[rank[g]].append(g)
pos = {}
for r, gs in by_rank.items():
    gs.sort()
    for i, g in enumerate(gs):
        pos[g] = ((i - (len(gs) - 1) / 2) * 3.0, r)


def label(g):
    (b0, b1), (c0,) = g
    return f"B0 after N{b0}\nB1 after N{b1}\nC0 after B{c0}"


fig = plt.figure(figsize=(15, 7.4))
gs = fig.add_gridspec(1, 2, width_ratios=[1.15, 1.45], wspace=0.08)

# ---------- left: the chain + one JLD_G ------------------------------------------------
ax = fig.add_subplot(gs[0, 0])
H = 20


def row(y, T, name, boxes):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.4)
    for k in range(H // T + 1):
        ax.annotate("", xy=(k * T, y + 1.3), xytext=(k * T, y), arrowprops=dict(arrowstyle="->", lw=1.0))
    p = {}
    for k, x0 in boxes.items():
        bw = 1.5
        ax.add_patch(Rectangle((x0, y + 0.2), bw, 0.85, fc="white", ec="black", lw=1.2, zorder=3))
        ax.text(x0 + bw / 2, y + 0.62, f"{name}{k}", ha="center", va="center", fontsize=9, zorder=4)
        p[k] = x0 + bw / 2
    return p


pa = row(9.0, 5, "A", {k: 5 * k + 0.25 for k in range(4)})
ax.plot([-0.3, H + 0.3], [6.3, 6.3], color="black", lw=1.4)
pn = {}
for k, g in enumerate(GATES):                     # gate slots with the frames inside
    ax.add_patch(Rectangle((g, 6.3 + 0.12), 1, 1.0, fc="#dfe9f5", ec="#5b7fa6", lw=1.0, zorder=2))
    ax.add_patch(Rectangle((g, 6.3 + 0.2), 1, 0.85, fc="white", ec="black", lw=1.2, zorder=3))
    ax.text(g + 0.5, 6.3 + 0.62, f"N{k}", ha="center", va="center", fontsize=8.5, zorder=4)
    pn[k] = g + 0.5
pb = row(3.6, 10, "B", {0: 0.25, 1: 10.25})
pc = row(0.9, 20, "C", {0: 0.25})
for k in range(4):
    ax.annotate("", xy=(pn[k] - 0.3, 7.15), xytext=(pa[k] + 0.3, 9.2), arrowprops=dict(arrowstyle="->", lw=0.9, color="#5b7fa6"))
ax.text(-0.5, 9.62, "A (ECU1)\nT=5", ha="right", va="center", fontsize=8.5)
ax.text(-0.5, 6.92, "N: gate to ECU2\nevery 5 ms, offset 4\narrives 5, 10, 15, 20", ha="right", va="center", fontsize=8.3)
ax.text(-0.5, 4.22, "B (ECU2)\nT=10", ha="right", va="center", fontsize=8.5)
ax.text(-0.5, 1.52, "C (ECU2)\nT=20", ha="right", va="center", fontsize=8.5)
g0 = ((0, 1), (1,))                  # drawn: the minimal safe JLD_G that survives the gates later
(b0, b1), (c0,) = g0
ax.annotate("", xy=(pb[0] + 0.2, 4.65), xytext=(pn[b0], 6.5), arrowprops=dict(arrowstyle="->", lw=1.6))
ax.annotate("", xy=(pb[1], 4.65), xytext=(pn[b1] + 0.2, 6.5), arrowprops=dict(arrowstyle="->", lw=1.6))
ax.annotate("", xy=(pc[0] + 0.5, 1.95), xytext=(pb[c0], 3.8), arrowprops=dict(arrowstyle="->", lw=1.6))
ax.text(10, 14.4, "Chain A → N → B → C, periods 5 / 5 / 10 / 20, WCET 1, hyperperiod 20, L = 18.\n"
                  "N$_k$ carries A$_k$'s frame to ECU2 (fixed dependency A$_k$ → N$_k$, thin arrows).",
        ha="center", va="top", fontsize=10)
ax.text(10, 12.6, "A JLD$_G$ = one dependency per consumer job:\nB0 after N?,  B1 after N?,  C0 after B?", ha="center", va="top", fontsize=10)
ax.text(10, -0.5, f"Drawn: B0 after N{b0}, B1 after N{b1}, C0 after B{c0}.   C0's data comes from B1 ← N1 ← A1.\n"
                  "Worst-case DA of C0 = d(C0) − r(A1) = 20 − 5 = 15 < 18: latency-safe.\n"
                  "Candidate lists use the gates: B0 must start by 9, only N0 arrives in time;\n"
                  "B1 must start by 19: N0, N1, N2 arrive in time.",
        ha="center", va="top", fontsize=9.5)
ax.set_xlim(-0.6, 20.6)
ax.set_ylim(-4.0, 14.8)
ax.axis("off")

# ---------- right: all JLD_G by freshness -----------------------------------------------
ax = fig.add_subplot(gs[0, 1])
for g, h in covers:
    (x0, y0), (x1, y1) = pos[g], pos[h]
    ax.plot([x0, x1], [y0, y1], color="#999999", lw=0.9, zorder=1)
for g in nodes:
    x, y = pos[g]
    fc = "#c8e6c9" if safe[g] else "#eeeeee"
    ec = "#c0392b" if g in minimal else ("#2e7d32" if safe[g] else "#999999")
    lw = 2.8 if g in minimal else 1.2
    ax.add_patch(Rectangle((x - 1.35, y - 0.36), 2.7, 0.72, fc=fc, ec=ec, lw=lw, zorder=2))
    ax.text(x, y, label(g), ha="center", va="center", fontsize=7.6, zorder=3, linespacing=1.15)
ymin, ymax = min(rank.values()), max(rank.values())
ax.set_xlim(-9.6, 8.2)
ax.set_ylim(ymin - 0.7, ymax + 0.75)
ax.set_xticks([]); ax.set_yticks([])
ax.annotate("", xy=(-8.6, ymax + 0.4), xytext=(-8.6, ymin - 0.4), arrowprops=dict(arrowstyle="->", lw=1.4))
ax.text(-8.9, (ymin + ymax) / 2, "fresher precedences", rotation=90, ha="right", va="center", fontsize=10)
ax.set_title(f"All {len(nodes)} JLD$_G$ of this chain on this GCL.  A line joins two that differ in one dependency by one job.\n"
             f"Green = latency-safe ({len(S)}).  Grey = not safe.  Red box = minimal safe ({len(minimal)}): "
             "safe, and every JLD$_G$ one step below is grey.", fontsize=10)
fig.savefig(OUT / "hasse_net.png", dpi=180, bbox_inches="tight")
print(len(nodes), len(S), sorted(minimal))
