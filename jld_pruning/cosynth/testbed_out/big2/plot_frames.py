"""plot_frames.py <run dir>: per-frame arrival error over the run (frames.csv from frame_log.py) for the ES3->ES1 flows
and the ES1->ES3 flows, plus the in-run switch gate probe (inrun.txt) at three phases -> <run dir>/frame_errors.png"""
import csv, os, re, sys, time
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

rd = sys.argv[1]
rows = list(csv.DictReader(open(os.path.join(rd, "frames.csv"))))
t0 = min(float(r["time_local"]) for r in rows)
ES3_ES1 = ["f_veh_sf", "f_veh_sd", "f_veh_cruise", "f_ctrl_sd", "f_pred_bpp", "f_pred_cruise"]
ES1_ES3 = ["f_pv_ctrl", "f_pv_cv", "f_pv_pe", "f_sd_gate", "f_dag_olf", "f_sf_ctrl", "f_sf_omtm"]
fig, axes = plt.subplots(2, 1, figsize=(13, 8), sharex=True)
for ax, names, title in ((axes[0], ES3_ES1, "ES3 -> ES1 flows: frame arrival - planned arrival (ms), one point per frame (multi-datagram flows not shown)"),):
    for name in names:
        jobs = sorted({int(r["job"]) for r in rows if r["flow"] == name})
        for k in jobs:
            pts = [(float(r["time_local"]) - t0, float(r["diff_us"]) / 1e3) for r in rows if r["flow"] == name and int(r["job"]) == k]
            if pts:
                ax.plot([p[0] for p in pts], [p[1] for p in pts], ".", ms=2, label=f"{name} job {k}")
    ax.axhline(0, color="k", lw=0.5)
    ax.set_ylabel("arrival - planned (ms)"); ax.set_title(title, fontsize=10)
    ax.legend(fontsize=6, ncol=4, markerscale=4); ax.grid(alpha=0.3)
# in-run gate probe: delay at three phases of the 10-ms gate cycle vs time
p = os.path.join(rd, "inrun.txt")
if os.path.exists(p):
    series = {}
    for line in open(p):
        m = re.match(r"\s+(\d\d:\d\d:\d\d)\s+(.*)", line)
        if not m or "-" in m.group(2).replace("- ", "x"):
            continue
        vals = m.group(2).split()
        if len(vals) != 20:
            continue
        hh, mm, ss = map(int, m.group(1).split(":"))
        lt = time.localtime(t0)
        ts = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, ss, 0, 0, -1)) - t0
        for ph in (1.0, 3.0, 6.5, 7.0):
            v = vals[int(ph * 2)]
            if v != "-":
                series.setdefault(ph, []).append((ts, float(v) / 1e3))
    for ph, pts in series.items():
        axes[1].plot([p[0] for p in pts], [p[1] for p in pts], "o-", ms=3, label=f"probe sent at phase {ph:.1f} ms")
    axes[1].set_title("switch gate probe from ES3 (bypasses the host shaper): delay vs time; installed gate: open 0.6-4.0 and 5.6-7.0 ms", fontsize=10)
    axes[1].set_ylabel("probe delay (ms)"); axes[1].legend(fontsize=7); axes[1].grid(alpha=0.3)
axes[1].set_xlabel("time since the first captured flow frame (s)")
fig.suptitle("150-s run: arrival error of every frame, and the switch gates measured during the run", fontsize=11)
fig.tight_layout()
fig.savefig(os.path.join(rd, "frame_errors.png"), dpi=130)
print("wrote", os.path.join(rd, "frame_errors.png"))
