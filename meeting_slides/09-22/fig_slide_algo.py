"""Algorithm slide figure: left = the three steps with complexities, right = the branch tree of
the running example (A=5, B=10, C=20, L=18)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from pathlib import Path

OUT = Path(__file__).resolve().parent
fig = plt.figure(figsize=(16, 7.6))
gs = fig.add_gridspec(1, 2, width_ratios=[1.0, 1.15], wspace=0.03)


def box(ax, x, y, w, h, text, fc="white", ec="black", fs=8.6, lw=1.3, sub=None):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", fc=fc, ec=ec, lw=lw, zorder=2))
    ax.text(x + 0.18, y + h - 0.12, text, ha="left", va="top", fontsize=fs, zorder=3, linespacing=1.3)
    if sub:
        ax.text(x + w - 0.15, y + 0.1, sub, ha="right", va="bottom", fontsize=8, color="#555555", zorder=3, style="italic")


def arrow(ax, x0, y0, x1, y1, lw=1.4):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="->", lw=lw))


# ---------------- left: the steps -----------------------------------------------
ax = fig.add_subplot(gs[0, 0])
ax.set_xlim(0, 10)
ax.set_ylim(0, 10)
ax.axis("off")
box(ax, 0.2, 8.15, 9.6, 1.65,
    "Step 0 — tables\n"
    "• demand θ per sink job: its source must be ≥ θ\n"
    "• floor Λ / ceiling H per job: oldest / freshest source it can have\n"
    "• reverse topological order of the tasks",
    fc="#eeeeee", sub="O(Σ jobs on chains)")
arrow(ax, 5, 8.15, 5, 7.65)
box(ax, 0.2, 4.0, 9.6, 3.6,
    "Step 1 — backward sweep: tasks sinks-first; per edge; consumer jobs oldest first\n"
    "allowed choices S of a consumer job:\n"
    "  1. no demand → { oldest legal producer }\n"
    "  2. producer task is the chain source → { oldest producer ≥ demand }\n"
    "  3. otherwise → every producer that (i) is not older than the previous\n"
    "      job's precedence, (ii) can reach the demand, (iii) whose predecessor\n"
    "      would not reach it on its own\n"
    "for each p ∈ S: precedence := p, hand the demand to p, recurse, undo\n"
    "|S| > 1 = branch;   every job assigned = one candidate",
    fc="#fff8e1", sub="O(J · w · #chains) per branch")
arrow(ax, 5, 4.0, 5, 3.5)
box(ax, 0.2, 1.75, 9.6, 1.75,
    "Step 2 — exact tightness check per candidate\n"
    "• compute the true source of every job (forward pass)\n"
    "• keep iff safe and every single precedence moved one producer\n"
    "   staler breaks safety",
    fc="#e3f2fd", sub="O(J · #chains) per candidate")
arrow(ax, 5, 1.75, 5, 1.25)
box(ax, 0.2, 0.05, 9.6, 1.2,
    "Output = exactly the set of minimal safe JLD$_G$ (proved)\n"
    "total O(K · J · w · #chains), K = #candidates ≥ #minimal\n"
    "chains sharing no edge are independent: their minimal sets multiply",
    fc="#c8e6c9")

# ---------------- right: branch tree of the example -----------------------------
ax = fig.add_subplot(gs[0, 1])
ax.set_xlim(0, 10)
ax.set_ylim(0, 10)
ax.axis("off")
ax.set_title("The sweep on A → B → C (periods 5 / 10 / 20, L = 18):  12 JLD$_G$ never listed, 2 candidates, 2 minimal safe",
             fontsize=9.5)
box(ax, 1.6, 8.75, 6.8, 0.8, "Step 0:  C0 needs source ≥ A1      (θ = ⌊(20 − 18)/5⌋ + 1 = 1)", fc="#eeeeee")
arrow(ax, 3.8, 8.75, 2.5, 7.85)
arrow(ax, 6.2, 8.75, 7.5, 7.85)
box(ax, 0.1, 6.55, 4.8, 1.3,
    "edge B→C, case 3\n"
    "C0 after B0  (oldest allowed)\n"
    "→ B0 takes \"source ≥ A1\"", fc="#fff8e1")
box(ax, 5.1, 6.55, 4.8, 1.3,
    "edge B→C, case 3\n"
    "C0 after B1  (B0 on its own stays at A0 < A1)\n"
    "→ B1 takes \"source ≥ A1\"", fc="#fff8e1")
arrow(ax, 2.5, 6.55, 2.5, 5.95)
arrow(ax, 7.5, 6.55, 7.5, 5.95)
box(ax, 0.1, 4.45, 4.8, 1.5,
    "edge A→B, case 2  (A is the source task)\n"
    "B0: after max(A0, θ = A1) = A1\n"
    "B1: no demand → oldest, not older than B0's = A1\n"
    "", fc="#fff8e1")
box(ax, 5.1, 4.45, 4.8, 1.5,
    "edge A→B, case 1 / case 2\n"
    "B0: no demand → oldest = A0\n"
    "B1: after max(A1, A0, θ = A1) = A1", fc="#fff8e1")
arrow(ax, 2.5, 4.45, 2.5, 3.85)
arrow(ax, 7.5, 4.45, 7.5, 3.85)
box(ax, 0.1, 2.05, 4.8, 1.8,
    "candidate: B0 after A1, B1 after A1, C0 after B0\n"
    "Step 2: B0 one staler → source A0 → unsafe ✓\n"
    "B1, C0 cannot move\n"
    "→ minimal safe", fc="#e3f2fd")
box(ax, 5.1, 2.05, 4.8, 1.8,
    "candidate: B0 after A0, B1 after A1, C0 after B1\n"
    "Step 2: C0 one staler → source A0 → unsafe ✓\n"
    "B1 one staler → outside window; B0 cannot move\n"
    "→ minimal safe", fc="#e3f2fd")
ax.text(5, 1.1, "Both candidates survive: they are the two red boxes of the previous slide.\n"
                "In longer chains a candidate can fail Step 2, because case 3 only has an\n"
                "estimate of the previous job's source.",
        ha="center", va="center", fontsize=9)
fig.savefig(OUT / "slide_algo.png", dpi=180, bbox_inches="tight")
print("written")
