"""Page 17 table: the chain / DAG experiment (jld_pruning/cosynth/figures/exp_tsn_merge_dag.jsonl), both platform profiles together."""
import json
import statistics as st
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "jld_pruning" / "cosynth" / "figures" / "exp_tsn_merge_dag.jsonl"
rows = []
for line in SRC.read_text().splitlines():
    if line.strip():
        rows += json.loads(line)["rows"]
rows = [r for r in rows if not r.get("dropped") and r["tsn"] is not None and r["plain"] is not None]

ORDER = [("chains 2x4", "chains 2 × 4"), ("chains 3x5", "chains 3 × 5"), ("chains 3x8", "chains 3 × 8"), ("chains 4x8", "chains 4 × 8"),
         ("dag 3-4-3", "DAG 3-4-3"), ("dag 3-4-4-3", "DAG 3-4-4-3"), ("dag 4-5-5-4", "DAG 4-5-5-4"),
         ("dag 4-6-6-6-4", "DAG 4-6-6-6-4"), ("dag 5-7-7-7-5", "DAG 5-7-7-7-5"), ("dag 6-8-8-8-6", "DAG 6-8-8-8-6")]


def line(rs):
    bad = [r for r in rs if r["tsn"] is False]
    caught = sum(1 for r in bad if r["two+in"] is False)
    plat = len({(r["profile"], r["title"], r["seed"]) for r in rs})
    return dict(plat=plat, tasks=round(st.mean(r["tasks"] for r in rs)), rows=f"{min(r['rows'] for r in rs)}–{max(r['rows'] for r in rs)}",
                sets=len(rs), bad=len(bad), caught=caught, pct=100 * caught / max(len(bad), 1), missed=len(bad) - caught)


table = [(label, line([r for r in rows if r["title"] == key])) for key, label in ORDER]
tot = line(rows)
bad = [r for r in rows if r["tsn"] is False]
only = [r for r in bad if r["plain"] is True]
notes = dict(fifo_only=len(only), fifo_caught=sum(1 for r in only if r["two+in"] is False),
             fifo_caught_two=sum(1 for r in only if r["two"] is False),
             two=sum(1 for r in bad if r["two"] is False),
             wrong=sum(1 for r in rows if r["tsn"] is True and r["two+in"] is False),
             try1=sum(1 for r in bad if r["two+in"] is True and r.get("try1") == "reject"),
             try1_to=sum(1 for r in bad if r["two+in"] is True and r.get("try1") == "timeout"),
             med_c=st.median(r["t_two+in"] for r in rows), mean_c=st.mean(r["t_two+in"] for r in rows),
             med_s=st.median(r["t_exact"] for r in rows), mean_s=st.mean(r["t_exact"] for r in rows),
             faster=100 * sum(1 for r in rows if r["t_two+in"] < r["t_exact"]) / len(rows))

# ---- markdown for slides.md
md = ["| Application | instances | tasks | JLD sets | not schedulable | rejected | missed |", "|---|---|---|---|---|---|---|"]
for label, d in table:
    md.append(f"| {label} | {d['plat']} | {d['tasks']} | {d['sets']:,} | {d['bad']:,} | {d['caught']:,} ({d['pct']:.1f}%) | {d['missed']} |")
md.append(f"| **all** | {tot['plat']} | | {tot['sets']:,} | {tot['bad']:,} | {tot['caught']:,} ({tot['pct']:.1f}%) | {tot['missed']} |")
print("\n".join(md))
print(f"\nFIFO-only {notes['fifo_only']}: rejected {notes['fifo_caught']} (two rules alone {notes['fifo_caught_two']}); two rules alone {notes['two']} / {tot['bad']} = {100*notes['two']/tot['bad']:.1f}%;"
      f" false rejections {notes['wrong']}; one level of trying rejects {notes['try1']} of the {tot['missed']} missed, {notes['try1_to']} timed out;"
      f" check median {notes['med_c']:.2f} s mean {notes['mean_c']:.2f} s, solver median {notes['med_s']:.2f} s mean {notes['mean_s']:.2f} s, check faster in {notes['faster']:.0f}%")

# ---- PNG
fig, ax = plt.subplots(figsize=(13.5, 5.6))
ax.axis("off")
cols = ["Application", "instances", "tasks", "JLD sets", "not schedulable", "rejected", "missed"]
cells = [[label, d["plat"], d["tasks"], f"{d['sets']:,}", f"{d['bad']:,}", f"{d['caught']:,}  ({d['pct']:.1f}%)", d["missed"]] for label, d in table]
cells.append(["all", tot["plat"], "", f"{tot['sets']:,}", f"{tot['bad']:,}", f"{tot['caught']:,}  ({tot['pct']:.1f}%)", tot["missed"]])
t = ax.table(cellText=cells, colLabels=cols, cellLoc="center", colLoc="center", bbox=[0.0, 0.22, 1.0, 0.78],
             colWidths=[0.19, 0.12, 0.10, 0.13, 0.16, 0.19, 0.11])
t.auto_set_font_size(False)
t.set_fontsize(10.5)
for (r, c), cell in t.get_celld().items():
    cell.set_edgecolor("#9e9e9e")
    if r == 0:
        cell.set_text_props(fontweight="bold")
        cell.set_facecolor("#eeeeee")
    if r == len(cells):
        cell.set_text_props(fontweight="bold")
    if c == 0:
        cell.set_text_props(ha="left")
        cell._loc = "left"
ax.set_title("Chains and layered DAGs on a fixed network (4 ECUs, 3 switches in a line).  An instance = one random draw of tasks, their mapping to ECUs,\n"
             "edges, frame lengths and queues; 12 JLD sets per instance.  Half of the instances have one CU per ECU, half one CU per task.\n"
             "Rejected = Rule 1 + Rule 2 (a)(b)(c).  Reference: CP-SAT on the same JLD set.", fontsize=10, loc="left")
foot = (f"Only because of FIFO: {notes['fifo_only']} sets, {notes['fifo_caught']} rejected ({notes['fifo_caught_two']} without Rule 2(c)).   "
        f"Rule 1 + Rule 2(a)(b) alone: {notes['two']:,} ({100*notes['two']/tot['bad']:.1f}%).   False rejections: {notes['wrong']}.\n"
        f"Of the {tot['missed']} missed, one level of trying rejects {notes['try1']}; {notes['try1_to']} ran out of its 60 s.   "
        f"Time per set, check vs CP-SAT: median {notes['med_c']:.2f} s vs {notes['med_s']:.2f} s (check faster in {notes['faster']:.0f}% of the sets), "
        f"mean {notes['mean_c']:.1f} s vs {notes['mean_s']:.2f} s.")
ax.text(0.0, 0.17, foot, transform=ax.transAxes, fontsize=9.5, va="top", ha="left")
fig.savefig(HERE / "eval_dag_table.png", dpi=170, bbox_inches="tight")
print("written", HERE / "eval_dag_table.png")
