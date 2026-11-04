"""plot_edge_tb.py: ONE remote edge (veh -> sf, flow f_veh_sf) in ONE hyperperiod of run TBBIG2_22 (hp starting at
UTC 1792622620.800 = TAI 1792622657.800), as a schedule figure: producer jobs, the ES3 host shaper window, the class-7
gate windows of the four switch ports on the path (installed, and shifted by the -1.4 ms measured in that run), the
planned transmission instant on every hop, the measured departure from ES3 and arrival at ES1, and the consumer jobs.
-> runs/TBBIG2_22/edge_veh_sf_hp.png"""
import csv, json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.join(HERE, "runs", "TBBIG2_22")
DEP = os.path.join(HERE, "deploy", "big2a")
HP_TAI_NS = 1792622657_800_000_000          # start of the hyperperiod shown (job logs are TAI)
HP_UTC = 1792622620.800                      # same instant on the capture clock (UTC = TAI - 37 s)
SHIFT = -1.4                                 # ms, gate shift measured by the in-run probe in this run
FLOW = "f_veh_sf"
# measured in this hyperperiod (from cap_rs_out.txt / cap_cnc.txt, see the session log): departure from ES3, arrival at ES1
DEPART = [1.303, 26.302, 51.302, 76.301]
ARRIVE = [1.375, 29.420, 51.375, 79.419]

tb = json.load(open(os.path.join(DEP, "tb.json")))
gcl = json.load(open(os.path.join(DEP, "gcl.json")))
sched, tasks, flows = tb["sched_us"], tb["tasks"], tb["flows"]
f = flows[FLOW]
hops = f["route"]                                                   # es3>s8, s8>s6, s6>s4, s4>s2, s2>es1
PORT = {"s8>s6": "192.168.0.8:sw0p4", "s6>s4": "192.168.0.6:sw0p5", "s4>s2": "192.168.0.4:sw0p4", "s2>es1": "192.168.0.2:sw0p2"}
cyc = gcl["cycle_us"] / 1000.0
n = 100000 // tasks["veh"]["T"]


def jobs(csvfile):
    out = []
    for r in csv.DictReader(open(csvfile)):
        p = int(r["planned_ns"])
        if HP_TAI_NS <= p < HP_TAI_NS + 100_000_000:
            out.append(((p - HP_TAI_NS) / 1e6, (int(r["start_ns"]) - HP_TAI_NS) / 1e6, (int(r["end_ns"]) - HP_TAI_NS) / 1e6))
    return sorted(out)


veh = jobs(os.path.join(RUN, "rs", "sim_rs.csv"))
sf = jobs(os.path.join(RUN, "sf_cnc.csv"))

rows = ["veh job (ES3 cpu2)", "ES3 host shaper, class 7", *[f"port {h} ({PORT[h]}) class-7 gate" for h in hops[1:]], "sf job (ES1 cpu1)"]
fig, (ax, axz) = plt.subplots(2, 1, figsize=(15, 12))
Y = {r: len(rows) - 1 - i for i, r in enumerate(rows)}

def draw(ax, lo, hi, zoom=False):
    # producer / consumer jobs: planned (outline) and measured (filled)
    for t, C, y, col in ((veh, tasks["veh"]["C"] / 1000.0, Y[rows[0]], "tab:blue"), (sf, tasks["sf"]["C"] / 1000.0, Y[rows[-1]], "tab:purple")):
        for pl, st, en in t:
            ax.add_patch(Rectangle((pl, y - 0.3), C, 0.6, fill=False, ec=col, lw=1, ls="--"))
            ax.add_patch(Rectangle((st, y - 0.2), max(en - st, 0.15), 0.4, fc=col, ec=col, alpha=0.9))
    # host shaper windows of class 7 on ES3: [first-hop instant, + length + 200 us] of every class-7 flow sent by ES3
    y = Y[rows[1]]
    for name, g in flows.items():
        if tasks[g["src"]]["cu"].startswith("es3") and g["queue"] == 7:
            for k in range(100000 // tasks[g["src"]]["T"]):
                s = sched[f"{name}.{k}@{g['route'][0]}"] / 1000.0
                ax.add_patch(Rectangle((s, y - 0.3), (g["length"] + 200) / 1000.0, 0.6, fc="tab:green", alpha=0.5, ec="none"))
    # switch ports: installed class-7 windows (green) unfolded over the hyperperiod, and the same windows shifted (red outline)
    for h in hops[1:]:
        y = Y[f"port {h} ({PORT[h]}) class-7 gate"]
        for a, b in gcl["ports"][PORT[h]]["7"]:
            for c in range(int(100 / cyc)):
                ax.add_patch(Rectangle((c * cyc + a / 1000.0, y - 0.3), (b - a) / 1000.0, 0.6, fc="tab:green", alpha=0.35, ec="none"))
                ax.add_patch(Rectangle((c * cyc + a / 1000.0 + SHIFT, y - 0.3), (b - a) / 1000.0, 0.6, fill=False, ec="tab:red", lw=1))
    # planned transmission instant of the frame on every hop (black tick), measured departure (blue) and arrival (red)
    for k in range(n):
        for h in hops:
            y = Y[rows[1]] if h == hops[0] else Y[f"port {h} ({PORT[h]}) class-7 gate"]
            t = sched[f"{FLOW}.{k}@{h}"] / 1000.0
            ax.plot([t, t], [y - 0.35, y + 0.35], color="k", lw=1.5)
        ax.plot([DEPART[k]], [Y[rows[1]] + 0.45], marker="v", color="tab:blue", ms=7)
        ax.plot([ARRIVE[k]], [Y[rows[-1]] + 0.45], marker="v", color="tab:red", ms=7)
        planned_arr = (sched[f"{FLOW}.{k}@{hops[-1]}"] + f["length"]) / 1000.0
        ax.annotate(f"job {k}: arrived {ARRIVE[k] - planned_arr:+.2f} ms vs plan", (ARRIVE[k], Y[rows[-1]] + 0.6), fontsize=8,
                    ha="left", color="tab:red")
        ax.plot([DEPART[k], ARRIVE[k]], [Y[rows[1]] + 0.45, Y[rows[-1]] + 0.45], color="gray", lw=0.6, ls=":")
    ax.set_yticks([Y[r] for r in rows]); ax.set_yticklabels(rows, fontsize=9)
    ax.set_xlim(lo, hi); ax.set_ylim(-0.7, len(rows) - 0.2); ax.set_xlabel("ms in the hyperperiod")
    ax.grid(axis="x", alpha=0.3)
    ax.set_title("One hyperperiod (70 s into the run): the edge vehicle -> stop filter (class 7, 804 B).  dashed = planned job, filled = measured job;\n"
                 f"green = window as installed, red outline = window shifted {SHIFT:+.1f} ms (in-run probe); black tick = planned hop; "
                 "blue/red triangle = measured departure ES3 / arrival ES1", fontsize=9)

    if zoom:
        ax.set_title('zoom on job 1: planned hop at 26.32 is inside the installed window (green) but outside the shifted one (red); the frame waits for the next shifted opening at 29.2 and arrives 29.42', fontsize=9)
draw(ax, 0, 100)
draw(axz, 24, 31, zoom=True)
fig.tight_layout()
out = os.path.join(RUN, "edge_veh_sf_hp.png")
fig.savefig(out, dpi=130); print("wrote", out)
print("veh jobs (planned, start, end) ms:", [(round(a, 3), round(b, 3), round(c, 3)) for a, b, c in veh])
print("sf jobs:", [(round(a, 3), round(b, 3), round(c, 3)) for a, b, c in sf])
print("planned hops:", {k: [sched[f"{FLOW}.{k}@{h}"] / 1000.0 for h in hops] for k in range(n)})

# zoom-only figure for the slides (10-22): job 1 of the hyperperiod, 24-31 ms
fig2, axz2 = plt.subplots(figsize=(15, 6.5))
draw(axz2, 24, 31, zoom=True)
axz2.set_title("Job 1 of the hyperperiod (24-31 ms): dashed = planned job, filled = measured job; green = gate window as installed, "
               f"red outline = the same window shifted {SHIFT:+.1f} ms (measured);\nblack tick = planned transmission on that hop; "
               "blue triangle = measured departure from ES3; red triangle = measured arrival at ES1", fontsize=10)
fig2.tight_layout()
out2 = os.path.join(RUN, "edge_veh_sf_zoom.png")
fig2.savefig(out2, dpi=130); print("wrote", out2)
