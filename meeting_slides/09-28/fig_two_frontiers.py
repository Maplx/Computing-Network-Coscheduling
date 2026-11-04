"""Two frontiers on the running example A -> B -> C (5/10/20, WCET 1, L = 18), now with A -> B REMOTE
through one gate (TG 5, offset 4, 1 ms slot, frame 1 ms) and B -> C local.
Green = latency-safe (up-set, network-independent).  Blue hatch = realizable on this GCL (down-set,
contention-free least fixpoint).  Red box = minimal safe.  The network deletes one red box and keeps the other."""
import sys
import itertools
from collections import defaultdict
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

OUT = Path(__file__).resolve().parent
TA, TB, TC, W, L = 5, 10, 20, 1, 18
TG, OFF, TAU = 5, 4, 1
HP = 20
nA, nB, nC = HP // TA, HP // TB, HP // TC
# windows (strict register floor for the local edge B->C; remote edge A->B: 0..freshest that can finish before B's latest start)
winB = [list(range(0, max(k for k in range(nA) if k * TA + W <= (j + 1) * TB - W) + 1)) for j in range(nB)]
winC = [list(range(0, max(j for j in range(nB) if j * TB + W <= (c + 1) * TC - W) + 1)) for c in range(nC)]
# keep only order-preserving assignments
def seqs(wins):
    out = []
    for combo in itertools.product(*wins):
        if all(combo[i] <= combo[i + 1] for i in range(len(combo) - 1)):
            out.append(combo)
    return out
nodes = [(b, c) for b in seqs(winB) for c in seqs(winC)]
# restrict to the 12-node picture of the earlier slide: B0 in {0,1}, B1 in {1,2,3}? -> use the same windows as slide 3 (strict)
# slide-3 windows: B0 after A0/A1, B1 after A1/A2/A3 (strict register floor), C0 after B0/B1
winB = [[0, 1], [1, 2, 3]]
winC = [[0, 1]]
nodes = [(b, c) for b in seqs(winB) for c in seqs(winC)]


def theta(sink_deadline, T_src, L):
    return (sink_deadline - L) // T_src + 1


def safe(g):
    b, c = g
    src = b[c[0]]                      # C0 after B_{c0}, B_{c0} after A_{src}
    return src >= theta((0 + 1) * TC, TA, L)


def arrival(ready):
    g = OFF
    while g < ready:
        g += TG
    return g + TAU


def realizable(g):
    """contention-free least fixpoint: A on ECU1, B and C on ECU2 (dedicated), A->B remote, B->C local."""
    b, c = g
    sA = [k * TA for k in range(nA)]
    fA = [s + W for s in sA]
    arr = [arrival(f) for f in fA]
    sB, fB = [], []
    for j in range(nB):
        s = max(j * TB, arr[b[j]], fB[j - 1] if j else 0)
        if s + W > (j + 1) * TB:
            return False
        sB.append(s); fB.append(s + W)
    for k in range(nC):
        s = max(k * TC, fB[c[k]])
        if s + W > (k + 1) * TC:
            return False
    return True


S = {g for g in nodes if safe(g)}
R = {g for g in nodes if realizable(g)}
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


fig, ax = plt.subplots(figsize=(9.5, 7.6))
for g, h in covers:
    (x0, y0), (x1, y1) = pos[g], pos[h]
    ax.plot([x0, x1], [y0, y1], color="#999999", lw=0.9, zorder=1)
for g in nodes:
    x, y = pos[g]
    fc = "#c8e6c9" if g in S else "#eeeeee"
    ec = "#c0392b" if g in minimal else ("#2e7d32" if g in S else "#999999")
    lw = 2.8 if g in minimal else 1.2
    ax.add_patch(Rectangle((x - 1.35, y - 0.36), 2.7, 0.72, fc=fc, ec=ec, lw=lw, zorder=2))
    if g in R:
        ax.add_patch(Rectangle((x - 1.35, y - 0.36), 2.7, 0.72, fc="none", ec="#1f5fbf", lw=0, hatch="///", zorder=2.5, alpha=0.35))
    ax.text(x, y, label(g), ha="center", va="center", fontsize=7.6, zorder=3, linespacing=1.15)
ymin, ymax = min(rank.values()), max(rank.values())
ax.set_xlim(-8.6, 7.2)
ax.set_ylim(ymin - 0.7, ymax + 0.75)
ax.set_xticks([]); ax.set_yticks([])
ax.annotate("", xy=(-7.8, ymax + 0.4), xytext=(-7.8, ymin - 0.4), arrowprops=dict(arrowstyle="->", lw=1.4))
ax.text(-8.1, (ymin + ymax) / 2, "fresher precedences", rotation=90, ha="right", va="center", fontsize=10)
sol = S & R
ax.set_title(f"Chain A → N → B → C: N = frames of A on the gated hop to ECU2 (gate every 5 ms, offset 4), B → C local.\n"
             f"Green = latency-safe ({len(S)}), blue hatch = has a feasible schedule on this GCL ({len(R)}), "
             f"both = solutions ({len(sol)}).\nRed box = minimal safe ({len(minimal)}): the GCL deletes "
             f"{len(minimal - R)} and keeps {len(minimal & R)}; the kept one is the stalest solution.",
             fontsize=9.3)
fig.tight_layout()
fig.savefig(OUT / "two_frontiers.png", dpi=180, bbox_inches="tight")
print(len(nodes), "safe", len(S), "realizable", len(R), "solutions", sorted(sol), "minimal", sorted(minimal))
