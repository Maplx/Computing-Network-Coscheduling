"""Self-contained minimal-safe example: left = the chain and what a node means (timeline of
one JLD), right = all 12 JLDs ordered by freshness, safe ones green, minimal safe red-boxed."""
import sys
from pathlib import Path
import itertools
from collections import defaultdict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parents[2] / "jld_pruning"
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "cosynth"))
import ejld_core
ejld_core.FRESHNESS_POLICY = "strict"
from antichain import compose_sources, edge_sequences, leq, thresholds
from cosynth import Instance
from envelope import windows_of

OUT = Path(__file__).resolve().parent
inst = Instance((5, 10, 20), (1, 1, 1), ("cu0", "cu1", "cu2"), ("S1",) * 3,
                ((0, 1), (1, 2)), ("q3", "q3"), {}, 5, 2, (((0, 1, 2), 18),))
win = windows_of(inst)
thr = thresholds(inst)
seqs = [list(edge_sequences(w)) for w in win]
nodes = [tuple(map(tuple, c)) for c in itertools.product(*seqs)]
safe = {g: all(compose_sources(inst, [list(r) for r in g])[0][(2, m)] >= t for m, t in thr[0].items()) for g in nodes}
S = [g for g in nodes if safe[g]]
minimal = {g for g in S if not any(h != g and leq(h, g) for h in S)}
covers = [(g, h) for g in nodes for h in nodes
          if g != h and leq(g, h) and not any(k != g and k != h and leq(g, k) and leq(k, h) for k in nodes)]
rank = {g: sum(x for r in g for x in r) for g in nodes}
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
    return f"B0 after A{b0}\nB1 after A{b1}\nC0 after B{c0}"


fig = plt.figure(figsize=(15, 7.2))
gs = fig.add_gridspec(1, 2, width_ratios=[1.15, 1.45], wspace=0.08)

# ---------- left: the chain + one JLD drawn on the timeline ----------------------------
ax = fig.add_subplot(gs[0, 0])
H = 20


def row(y, T, name):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.5)
    for k in range(H // T + 1):
        ax.annotate("", xy=(k * T, y + 1.4), xytext=(k * T, y), arrowprops=dict(arrowstyle="->", lw=1.1))
    p = {}
    for k in range(H // T):
        x0 = k * T + 0.25
        bw = min(1.6, T - 0.6)
        ax.add_patch(Rectangle((x0, y + 0.2), bw, 0.9, fc="white", ec="black", lw=1.2, zorder=3))
        ax.text(x0 + bw / 2, y + 0.65, f"{name}{k}", ha="center", va="center", fontsize=9.5, zorder=4)
        p[k] = x0 + bw / 2
    return p


pa = row(7, 5, "A")
pb = row(3.5, 10, "B")
pc = row(0, 20, "C")
g0 = ((1, 1), (0,))                 # the minimal safe JLD drawn as example
(b0, b1), (c0,) = g0
ax.annotate("", xy=(pb[0] - 0.2, 4.65), xytext=(pa[b0], 7.15), arrowprops=dict(arrowstyle="->", lw=1.6))
ax.annotate("", xy=(pb[1], 4.65), xytext=(pa[b1] + 0.3, 7.15), arrowprops=dict(arrowstyle="->", lw=1.6))
ax.annotate("", xy=(pc[c0], 1.15), xytext=(pb[c0], 3.65), arrowprops=dict(arrowstyle="->", lw=1.6))
ax.text(10, 12.2, "Chain A → B → C, periods 5 / 10 / 20, WCET 1, hyperperiod 20,\nlatency bound L = 18 on the chain",
        ha="center", va="top", fontsize=10.5)
ax.text(10, 10.3, "A JLD$_G$ = one precedence per consumer job:\nB0 after A?,  B1 after A?,  C0 after B?\n"
                  "(\"after A1\" = B0 may only use data of A1 or a later A job)", ha="center", va="top", fontsize=10)
ax.text(10, -0.9, f"Drawn: the JLD$_G$  B0 after A{b0}, B1 after A{b1}, C0 after B{c0}\n"
                  "Worst-case age of C0 = d(C0) − r(source) = 20 − r(A1) = 15 < 18: latency-safe\n"
                  "Latency-safe ⇔ the source that C0's data comes from is A1 or later",
        ha="center", va="top", fontsize=10)
ax.set_xlim(-0.6, 20.6)
ax.set_ylim(-5.6, 13.8)
ax.axis("off")

# ---------- right: all JLDs by freshness ----------------------------------------------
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
ax.set_xticks([])
ax.set_yticks([])
ax.annotate("", xy=(-8.6, ymax + 0.4), xytext=(-8.6, ymin - 0.4), arrowprops=dict(arrowstyle="->", lw=1.4))
ax.text(-8.9, (ymin + ymax) / 2, "fresher precedences", rotation=90, ha="right", va="center", fontsize=10)
ax.set_title(f"All {len(nodes)} JLD$_G$s of this chain.  A line joins two JLD$_G$s that differ in one precedence by one producer.\n"
             f"Green = latency-safe ({len(S)}).  Grey = not safe.  Red box = minimal safe ({len(minimal)}):\n"
             "safe, and every JLD$_G$ one step below is grey.  Every green JLD$_G$ lies above one of the two red boxes.",
             fontsize=10)
fig.savefig(OUT / "slide3_hasse.png", dpi=180, bbox_inches="tight")
print(len(nodes), len(S), sorted(minimal))
