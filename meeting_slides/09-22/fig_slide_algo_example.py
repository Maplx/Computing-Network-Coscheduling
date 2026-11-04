"""The construction on A -> B -> C (periods 5/10/20, WCET 1, L = 18), step by step, timeline style.
Row 0: start.  Row 1: C0 decides (two branches).  Row 2: the A -> B edge in each branch + the check."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from pathlib import Path

OUT = Path(__file__).resolve().parent
H = 20
PUR, RED, GRN = "#8e44ad", "#c0392b", "#2e7d32"


def row(ax, y, T, name):
    ax.plot([-0.3, H + 0.3], [y, y], color="black", lw=1.4)
    for k in range(H // T + 1):
        ax.annotate("", xy=(k * T, y + 1.2), xytext=(k * T, y), arrowprops=dict(arrowstyle="->", lw=1.0))
    p = {}
    for k in range(H // T):
        x0 = k * T + 0.25
        bw = min(1.6, T - 0.6)
        ax.add_patch(Rectangle((x0, y + 0.18), bw, 0.8, fc="white", ec="black", lw=1.1, zorder=3))
        ax.text(x0 + bw / 2, y + 0.58, f"{name}{k}", ha="center", va="center", fontsize=9, zorder=4)
        p[k] = x0 + bw / 2
    return p


def tag(ax, x, y, text):
    ax.text(x, y, text, ha="left", va="center", fontsize=8.3, color=PUR,
            bbox=dict(boxstyle="round,pad=0.22", fc="white", ec=PUR, lw=1.0), zorder=5)


def panel(ax, title, c0=None, b=None, new=(), tags=None, note=None):
    """c0: index of B that C0 is after (or None); b: {j: i} B_j after A_i; new: names drawn red."""
    pa = row(ax, 7, 5, "A")
    pb = row(ax, 3.5, 10, "B")
    pc = row(ax, 0, 20, "C")
    if c0 is not None:
        col = RED if "C0" in new else "black"
        ax.annotate("", xy=(pb[c0], 3.65), xytext=(pc[0], 1.0), arrowprops=dict(arrowstyle="->", lw=1.7, color=col))
        tx, ty = ((pc[0] + pb[c0]) / 2 + 0.4, 2.2) if c0 == 0 else ((pc[0] + pb[c0]) / 2 + 1.6, 1.5)
        ax.text(tx, ty, f"C0 after B{c0}", fontsize=9, color=col)
    for j, i in (b or {}).items():
        col = RED if f"B{j}" in new else "black"
        ax.annotate("", xy=(pa[i], 7.15), xytext=(pb[j], 4.5), arrowprops=dict(arrowstyle="->", lw=1.7, color=col))
        mx, my = (pb[j] + pa[i]) / 2, 5.8
        if pa[i] > pb[j] + 0.5:      # arrow goes up-right: label below-right of it
            tx, ty = mx + 0.9, my - 0.55
        elif pa[i] < pb[j] - 0.5:    # arrow goes up-left: label above-right of it
            tx, ty = mx + 0.6, my + 0.4
        else:                        # vertical
            tx, ty = mx + 0.5, my
        ax.text(tx, ty, f"B{j} after A{i}", fontsize=9, color=col)
    pos = {"C0": (pc[0] + 1.0, 0.58), "B0": (pb[0] + 1.0, 4.08), "B1": (pb[1] + 1.0, 4.08)}
    for job, text in (tags or {}).items():
        tag(ax, pos[job][0], pos[job][1], text)
    ax.set_xlim(-0.6, 20.8)
    ax.set_ylim(-3.2 if note else -0.6, 8.6)
    ax.axis("off")
    ax.set_title(title, fontsize=9.8, loc="left")
    if note:
        ax.text(10, -0.9, note, ha="center", va="top", fontsize=9)


fig = plt.figure(figsize=(15, 10.4))
gs = fig.add_gridspec(3, 4, height_ratios=[0.62, 1.0, 1.25], hspace=0.4, wspace=0.25)

# ---- row 0: start -------------------------------------------------------------------
ax = fig.add_subplot(gs[0, 1:3])
panel(ax, "Start:  no precedence yet.  Only the sink job C0 has a demand:  source ≥ A1   (θ = ⌊(20 − 18)/5⌋ + 1 = 1)",
      tags={"C0": "demand: source ≥ A1"})

# ---- row 1: C0 decides --------------------------------------------------------------
ax = fig.add_subplot(gs[1, 0:2])
panel(ax, "Step 1, job C0 (case 3): allowed producers {B0, B1}, both pass (i)–(iii)  →  two branches\n"
          "Branch 1:  C0 after B0;  the demand moves onto B0",
      c0=0, new=("C0",), tags={"B0": "demand: source ≥ A1"})
ax = fig.add_subplot(gs[1, 2:4])
panel(ax, "(B1 is allowed because B0 on its own would stay at A0 < A1)\n"
          "Branch 2:  C0 after B1;  the demand moves onto B1",
      c0=1, new=("C0",), tags={"B1": "demand: source ≥ A1"})

# ---- row 2: edge A -> B -------------------------------------------------------------
ax = fig.add_subplot(gs[2, 0:2])
panel(ax, "Step 2, edge A → B in branch 1\n"
          "B0 has the demand (case 2): oldest A with index ≥ 1  →  A1\n"
          "B1 has no demand (case 1): oldest, not older than B0's  →  A1",
      c0=0, b={0: 1, 1: 1}, new=("B0", "B1"),
      note="Candidate 1:  B0 after A1,  B1 after A1,  C0 after B0\n"
           "Check: C0's source = A1 ≥ A1  ✓ safe.   B0 one step staler → source A0 → unsafe;\n"
           "B1 and C0 cannot move staler.   ⇒  minimal safe JLD$_G$")
ax = fig.add_subplot(gs[2, 2:4])
panel(ax, "Step 2, edge A → B in branch 2\n"
          "B0 has no demand (case 1): oldest  →  A0\n"
          "B1 has the demand (case 2): oldest A with index ≥ 1  →  A1",
      c0=1, b={0: 0, 1: 1}, new=("B0", "B1"),
      note="Candidate 2:  B0 after A0,  B1 after A1,  C0 after B1\n"
           "Check: C0's source = A1 ≥ A1  ✓ safe.   C0 one step staler (B0) → source A0 → unsafe;\n"
           "B1 one step staler → A0 < A1 unsafe;  B0 cannot move.   ⇒  minimal safe JLD$_G$")

fig.suptitle("The construction on A → B → C (periods 5 / 10 / 20, WCET 1, L = 18):  "
             "2 candidates built, both minimal safe, none of the other 10 JLD$_G$ ever visited",
             fontsize=11, y=0.985)
fig.savefig(OUT / "slide_algo_example.png", dpi=180, bbox_inches="tight")
print("written")
