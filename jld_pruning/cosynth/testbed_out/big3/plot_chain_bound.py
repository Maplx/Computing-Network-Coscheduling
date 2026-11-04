#!/usr/bin/env python3
"""plot_chain_bound.py <run dir> [out.png] -- per cause-effect chain, how many job chains (one per sink job in the
analysed window) have a measured data age within the bound L (DA <= L) and how many exceed it.  Reads the chain lines
of <run dir>/analysis.txt (analyze_cap); writes <run dir>/figs/chain_da_bound.png by default."""
import os, re, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

rd = sys.argv[1]
out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(rd, "figs", "chain_da_bound.png")
an = open(os.path.join(rd, "analysis.txt"), errors="replace").read()
REPORT_ONLY = set(x for x in os.environ.get("REPORT_ONLY", "").split(",") if x)   # 10-26: the 38 DAG chains are all judged
ORDER = ["S1", "Q1", "Q2", "P3", "P4", "P5", "P6", "P7", "P8", "P1", "P2", "E2E"]
GROUP = "TLRIV"     # 10-26: DAG chains T01.. (top lidar), L, R (left / right lidar), I (imu), V (vvc)
rows = {}
for l in an.splitlines():
    m = re.match(r"\s+([A-Z][A-Z0-9]*)\s+(\S+->\S+)\s+n=\s*(\d+)\s+min\s+([\d.]+)\s+med\s+([\d.]+)\s+p99\s+([\d.]+)"
                 r"\s+max\s+([\d.]+)\s+L\s+(\d+)\s+violations\s+(\d+)", l)
    if m and m.group(1) not in rows:
        rows[m.group(1)] = dict(n=int(m.group(3)), mx=float(m.group(7)), L=int(m.group(8)), out=int(m.group(9)))
names = [c for c in ORDER if c in rows] + sorted((c for c in rows if c not in ORDER),
                                                key=lambda c: (GROUP.index(c[0]) if c[0] in GROUP else 9, c))
cyc = re.search(r"cycles analysed: \d+\.\.\d+ \((\d+)\)", an)

INK, INK2, MUTED, GRID, BASE, SURF = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7", "#fcfcfb"
C_IN, C_OUT = "#2a78d6", "#eb6834"        # categorical slots 1 / 2 (validated: CVD dE 24.7, normal 33.6)
plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 9.5})
fig, ax = plt.subplots(figsize=(9.6, (0.42 if len(names) <= 20 else 0.27) * len(names) + 1.9), dpi=200)
fig.patch.set_facecolor(SURF); ax.set_facecolor(SURF)
ys = list(range(len(names)))[::-1]
xmax = max(r["n"] for r in rows.values())
for y, c in zip(ys, names):
    r = rows[c]; inside = r["n"] - r["out"]
    ax.barh(y, inside, height=0.56, color=C_IN, edgecolor=SURF, linewidth=1.2, zorder=3)
    if r["out"]:
        ax.barh(y, r["out"], left=inside, height=0.56, color=C_OUT, edgecolor=SURF, linewidth=1.2, zorder=3)
    pct = 100 * r["out"] / r["n"]
    ax.text(r["n"] + xmax * 0.012, y, f"{inside} within  /  {r['out']} outside  ({pct:.1f} % out)   max {r['mx']:.0f} ms",
            va="center", ha="left", color=INK, fontsize=8.8)
ax.set_yticks(ys)
ax.set_yticklabels([f"{c}   L = {rows[c]['L']} ms" + ("  (report only)" if c in REPORT_ONLY else "") for c in names], color=INK)
for t, c in zip(ax.get_yticklabels(), names):
    if c in REPORT_ONLY:
        t.set_color(INK2)
if any(c in REPORT_ONLY for c in names):
    ax.axhline(ys[names.index(next(c for c in names if c in REPORT_ONLY))] + 0.5, color=BASE, linewidth=0.8, zorder=1)
ax.set_xlim(0, xmax * 1.62)
ax.set_xlabel("job chains in the analysed window (one per sink job)", color=INK2)
ax.xaxis.grid(True, color=GRID, linewidth=0.6, zorder=0); ax.set_axisbelow(True)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color(BASE)
ax.tick_params(axis="x", colors=MUTED); ax.tick_params(axis="y", length=0)
h_in = plt.Rectangle((0, 0), 1, 1, color=C_IN); h_out = plt.Rectangle((0, 0), 1, 1, color=C_OUT)
ax.legend([h_in, h_out], ["within the bound (DA <= L)", "outside the bound (DA > L)"], loc="upper right",
          frameon=False, fontsize=8.8, labelcolor=INK)
tag = os.path.basename(os.path.normpath(rd)).replace("_reanalysis", "")
ax.set_title(f"{tag}: job chains within / outside the data-age bound per cause-effect chain"
             + (f"  ({cyc.group(1)} hyperperiods of 100 ms)" if cyc else ""), loc="left", color=INK, fontsize=10.5, pad=10)
fig.text(0.01, 0.01, "Job chain = a sink job traced back through the jobs it read to its source job; data age = sink finish - "
         "source start (measured).  Sink tasks with a 50-ms period have two job chains per hyperperiod.", color=INK2, fontsize=7.6)
fig.tight_layout(rect=(0, 0.03, 1, 1))
os.makedirs(os.path.dirname(out), exist_ok=True)
fig.savefig(out, facecolor=SURF)
print("written", out)
for c in names:
    r = rows[c]; print(f"  {c:4s} L {r['L']:4d}  within {r['n'] - r['out']:4d}  outside {r['out']:4d}  of {r['n']:4d}  max {r['mx']:.1f}")
